from ast import If, Pass
from pickle import FLOAT
import sys
import json
import os
import time
import datetime
from tkinter import NO
from typing import Self

import threading
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QFrame, QGridLayout,QSplitter,
    QGroupBox, QScrollArea, QSizePolicy, QGraphicsItem, QGraphicsScene, QGraphicsView, QGraphicsTextItem, QGraphicsRectItem, QMessageBox, QDialog, QLineEdit, QFormLayout,
    QCheckBox, QComboBox, QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QTextEdit, QSpinBox, QDoubleSpinBox, QTabWidget, QProgressBar, QInputDialog
)
from PyQt5.QtCore import Qt, QRectF, QPointF, QTimer, pyqtSignal, QThread,QMetaObject
from event_logger import log_event

import time
from PyQt5.QtGui import QPixmap, QPainter, QColor, QBrush, QFont
from PyQt5 import sip
import re

from tags import TagManager
from tag_selector_dialog_qt import TagSelectorDialogQt
from graphical_items_qt import EquipmentItem, TowerLampIndicatorItem
from plant_layout_panels_qt import (
    SystemHealthPanel, TimersPanel, InterfacePanel, InterlocksPanel, ManualControlPanel
)
import functools
import sqlite3
import pyodbc
import time 

from unified_modbus_poller import UnifiedModbusPoller
from settings_qt import load_settings
import user_db
from mes_data_viewer_tab_qt import get_sqlserver_conn_str

from laser_camera_control import *
from lamp_setting import TowerLampControl
# from main_app_qt import DeveloperBypassTab

LAYOUT_IMAGE = 'plant_layout.png'  # Use existing plant_layout.png file

# --- Worker Thread Classes for Socket Communication ---
from PyQt5.QtCore import QObject

class CameraWorker(QObject):
    finished = pyqtSignal(str, bool, object)  
    # signal: function_name, success, response/prog_num

    def __init__(self, camera_control, function_name, prog_num=None):
        super().__init__()
        self.camera_control = camera_control
        self.function_name = function_name
        self.prog_num = prog_num

    def run(self):
        try:
            if self.function_name == "_camera_program_change":
                cmd = f"PL,1,{self.prog_num}\r"
                success, response = self.camera_control.send_command(cmd)
                if not isinstance(response, str):
                    response = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                self.finished.emit(self.function_name, success, response)

            elif self.function_name == "_camera_compare":
                cmd = "PR\r"
                success, response = self.camera_control.send_command(cmd)
                if not isinstance(response, str):
                    response = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                self.finished.emit(self.function_name, success, response)

            elif self.function_name == "_camera_trg":
                cmd = "TRG\r"
                success, response = self.camera_control.send_command(cmd)
                if not isinstance(response, str):
                    response = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                self.finished.emit(self.function_name, success, response)

            else:
                self.finished.emit(self.function_name, False, f"Unknown camera function {self.function_name}")

        except Exception as e:
            self.finished.emit(self.function_name, False, f"Exception: {str(e)}")

class LaserWorker(QObject):
    finished = pyqtSignal(str, bool, object, object)  
    # signal: function_name, success, response, additional_data

    def __init__(self, laser_control, function_name, command=None, job_number=None, wx_cmd=None):
        super().__init__()
        self.laser_control = laser_control
        self.function_name = function_name
        self.command = command
        self.job_number = job_number
        self.wx_cmd = wx_cmd

    def run(self):
        try:
            if self.function_name == "_check_laser_ready":
                success, response = self.laser_control._send_raw(b'RX,Ready\r')
                laser_ready = b'READY' in response.upper() if success else False
                self.finished.emit(self.function_name, success, response, laser_ready)

            elif self.function_name == "_check_laser_error":
                success, response = self.laser_control._send_raw(b'RX,Error\r')
                laser_error = b'ERROR' in response.upper() if success else False
                self.finished.emit(self.function_name, success, response, laser_error)

            elif self.function_name == "_job_change":
                # WX command
                job_check_wx = f"WX,JobNo={self.job_number}\r"
                success, wx_response = self.laser_control._send_raw(job_check_wx.encode())
                wx_text = wx_response.decode(errors='ignore') if isinstance(wx_response, bytes) else str(wx_response)
                
                if success and wx_text.strip().startswith('WX,OK'):
                    # Wait 5 seconds then send RX command
                    time.sleep(5)
                    job_check_rx = f"RX,JobNo\r"
                    success, rx_response = self.laser_control._send_raw(job_check_rx.encode())
                    rx_text = rx_response.decode(errors='ignore') if isinstance(rx_response, bytes) else str(rx_response)
                    self.finished.emit(self.function_name, success, (wx_text, rx_text), self.job_number)
                else:
                    self.finished.emit(self.function_name, False, (wx_text, None), self.job_number)

            elif self.function_name == "_send_wx_command":
                success, response = self.laser_control._send_raw(self.wx_cmd.encode())
                response_text = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                self.finished.emit(self.function_name, success, response_text, self.wx_cmd)

            elif self.function_name == "_compare_wx_command_with_rx":
                success, response = self.laser_control._send_raw(self.command.encode())
                response_text = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                self.finished.emit(self.function_name, success, response_text, self.wx_cmd)

            elif self.function_name == "_laser_start_marking":
                mark_cmd = self.command or "WX,StartMarking=1\r"
                success, response = self.laser_control._send_raw(mark_cmd.encode())
                response_text = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                self.finished.emit(self.function_name, success, response_text, mark_cmd)

            else:
                self.finished.emit(self.function_name, False, f"Unknown laser function {self.function_name}", None)

        except Exception as e:
            self.finished.emit(self.function_name, False, f"Exception: {str(e)}", None)

# --- Advance Pulse Position Control Thread Classes ---
class ServoStatusManager:
    """Centralized servo status management to prevent conflicts and ensure UI synchronization"""
    
    def __init__(self, servo_control):
        self.servo_control = servo_control
        self._status_cache = {
            'connected': False,
            'servo_on': False,
            'position': 0.0,
            'velocity': 0.0,
            'state': 0,
            'state_name': 'Unknown',
            'error_status': False,
            'error_message': 'None'
        }
        self._status_lock = threading.Lock()
        self._status_subscribers = []  # UI components that need status updates
        self._last_update_time = 0
        self._update_interval = 0.2  # 200ms update interval
    
    def update_status(self):
        """Update servo status and notify all subscribers"""
        current_time = time.time()
        if current_time - self._last_update_time < self._update_interval:
            return  # Skip if not enough time has passed
        
        with self._status_lock:
            try:
                if self.servo_control:
                    self._status_cache['connected'] = self.servo_control.is_connected
                    self._status_cache['servo_on'] = self.servo_control.is_servo_on
                    self._status_cache['position'] = self.servo_control.get_position()
                    self._status_cache['velocity'] = self.servo_control.get_velocity()
                    self._status_cache['state'] = self.servo_control.get_state()
                    self._status_cache['state_name'] = self.servo_control.get_state_name()
                    
                    # Check for errors
                    if hasattr(self.servo_control, 'get_error'):
                        self._status_cache['error_status'] = self.servo_control.get_error()
                        self._status_cache['error_message'] = str(self.servo_control.get_error()) if self.servo_control.get_error() else 'None'
                else:
                    # Reset status if no servo control
                    self._status_cache = {
                        'connected': False,
                        'servo_on': False,
                        'position': 0.0,
                        'velocity': 0.0,
                        'state': 0,
                        'state_name': 'No Servo Control',
                        'error_status': True,
                        'error_message': 'No servo control available'
                    }
            except Exception as e:
                # Handle connection errors
                self._status_cache['error_status'] = True
                self._status_cache['error_message'] = f'Connection error: {str(e)}'
            
            self._last_update_time = current_time
            # Notify all subscribers
            self._notify_subscribers()
    
    def get_status(self):
        """Get current cached status"""
        with self._status_lock:
            return self._status_cache.copy()
    
    def add_subscriber(self, callback):
        """Add UI component that needs status updates"""
        if callback not in self._status_subscribers:
            self._status_subscribers.append(callback)
    
    def remove_subscriber(self, callback):
        """Remove UI component from status updates"""
        if callback in self._status_subscribers:
            self._status_subscribers.remove(callback)
    
    def _notify_subscribers(self):
        """Notify all UI components of status change"""
        for callback in self._status_subscribers:
            try:
                callback(self._status_cache)
            except Exception as e:
                print(f"Error notifying subscriber: {e}")
    
    def force_update(self):
        """Force immediate status update"""
        self._last_update_time = 0
        self.update_status()

# # --- Advance Pulse Position Control Thread Classes ---
# class AdvancePulsePositionThread(QThread):
#     """Separate thread for monitoring advance pulse position control."""
#     position_update = pyqtSignal(str)  # Signal for position updates
#     error_signal = pyqtSignal(str)     # Signal for errors

#     def __init__(self, tag_manager, modbus_io, parent=None):
#         super().__init__(parent)
#         self.tag_manager = tag_manager
#         self.modbus_io = modbus_io
#         self.running = False
#         self.advance_pulse_addr = None
#         self.left_pos_addr = None
#         self.right_pos_addr = None
#         self.center_pos_addr = None
#         self.reed_right_addr = None
#         self.reed_left_addr = None
#         self.reed_center_addr = None
#         self.bin1_left_addr = None
#         self.bin2_right_addr = None
#         self.last_advance_pulse_state = False
#         self.center_position_timers = []

#     def setup_addresses(self, parent_instance):
#         """Setup all required addresses using parent's get_address_by_description method."""
#         try:
#             self.advance_pulse_addr = parent_instance.get_address_by_description('ADVANCE PULSE', 60)
#             self.left_pos_addr = parent_instance.get_address_by_description('LEFT POSITION NEED', 58)
#             self.right_pos_addr = parent_instance.get_address_by_description('RIGHT POSITION NEED', 59)
#             self.center_pos_addr = parent_instance.get_address_by_description('ADVANCE PULSE', 60)

#             self.reed_right_addr = parent_instance.get_address_by_description('REED RIGHT FB', 51)
#             self.reed_left_addr = parent_instance.get_address_by_description('REED LEFT FB', 52)
#             self.reed_center_addr = parent_instance.get_address_by_description('REED CENTER FB', 53)

#             self.bin1_left_addr = parent_instance.get_address_by_description('BIN1 SELECT', 110)
#             self.bin2_right_addr = parent_instance.get_address_by_description('BIN2 SELECT', 111)

#             # Log setup results
#             self.position_update.emit(f"Advance pulse thread addresses setup complete")

#         except Exception as e:
#             self.error_signal.emit(f"Error setting up addresses: {e}")

#     def run(self):
#         """Main thread loop for monitoring advance pulse position control."""
#         self.running = True
#         while self.running:
#             try:
#                 # Check for advance pulse trigger
#                 if self.advance_pulse_addr is not None:
#                     advance_pulse = bool(self.tag_manager.get_value(self.advance_pulse_addr))

#                     if advance_pulse and not self.last_advance_pulse_state:
#                         # Rising edge detected - handle position control
#                         self.handle_advance_pulse_trigger()

#                     self.last_advance_pulse_state = advance_pulse

#                 # Check center position timers
#                 self.check_center_position_timers()

#                 # Sleep for fast response (10ms)
#                 time.sleep(0.01)

#             except Exception as e:
#                 self.error_signal.emit(f"Error in advance pulse thread: {e}")
#                 time.sleep(0.1)  # Longer sleep on error

#     def stop(self):
#         """Stop the thread."""
#         self.running = False
#         # Clean up timers
#         for timer in self.center_position_timers:
#             timer.stop()
#         self.center_position_timers.clear()

#     def handle_advance_pulse_trigger(self):
#         """Handle the advance pulse trigger and control position."""
#         try:
#             # Read current states
#             left_pos = bool(self.tag_manager.get_value(self.left_pos_addr)) if self.left_pos_addr else False
#             right_pos = bool(self.tag_manager.get_value(self.right_pos_addr)) if self.right_pos_addr else False
#             center_pos = bool(self.tag_manager.get_value(self.center_pos_addr)) if self.center_pos_addr else False

#             reed_right = bool(self.tag_manager.get_value(self.reed_right_addr)) if self.reed_right_addr else False
#             reed_left = bool(self.tag_manager.get_value(self.reed_left_addr)) if self.reed_left_addr else False
#             reed_center = bool(self.tag_manager.get_value(self.reed_center_addr)) if self.reed_center_addr else False
#             if self.advance_pulse_addr is not None:
#                     advance_pulse = bool(self.tag_manager.get_value(self.advance_pulse_addr))

#             # Control logic
#             if left_pos:
#                 self.control_left_position()
#             elif right_pos:
#                 self.control_right_position()
#             elif center_pos:
#                 self.control_center_position(reed_left, reed_right)
#             else:
#                 self.control_no_position()

#         except Exception as e:
#             self.error_signal.emit(f"Error handling advance pulse trigger: {e}")

#     def control_left_position(self):
#         """Control left position - BIN1 ON, BIN2 OFF."""
#         if self.modbus_io and self.bin1_left_addr:
#             self.modbus_io.write_output(self.bin1_left_addr, True)
#             self.tag_manager.set_value(self.bin1_left_addr, True)
#         if self.modbus_io and self.bin2_right_addr:
#             self.modbus_io.write_output(self.bin2_right_addr, False)
#             self.tag_manager.set_value(self.bin2_right_addr, False)
#         self.position_update.emit("Advance pulse: LEFT position - BIN1 ON, BIN2 OFF")

#     def control_right_position(self):
#         """Control right position - BIN2 ON, BIN1 OFF."""
#         if self.modbus_io and self.bin2_right_addr:
#             self.modbus_io.write_output(self.bin2_right_addr, True)
#             self.tag_manager.set_value(self.bin2_right_addr, True)
#         if self.modbus_io and self.bin1_left_addr:
#             self.modbus_io.write_output(self.bin1_left_addr, False)
#             self.tag_manager.set_value(self.bin1_left_addr, False)
#         self.position_update.emit("Advance pulse: RIGHT position - BIN2 ON, BIN1 OFF")

#     def control_center_position(self, reed_left, reed_right):
#         """Control center position based on current reed switch state."""
#         if reed_left:
#             # Move from left to center via BIN2
#             if self.modbus_io or self.bin2_right_addr:
#                 self.modbus_io.write_output(self.bin2_right_addr, True)
#                 self.tag_manager.set_value(self.bin2_right_addr, True)
#                 self.position_update.emit("Advance pulse: CENTER from LEFT - BIN2 ON")
#                 self.setup_center_position_timer(self.bin2_right_addr, "BIN2", "center from left")
#         elif reed_right:
#             # Move from right to center via BIN1
#             if self.modbus_io or  self.bin1_left_addr:
#                 self.modbus_io.write_output(self.bin1_left_addr, True)
#                 self.tag_manager.set_value(self.bin1_left_addr, True)
#                 self.position_update.emit("Advance pulse: CENTER from RIGHT - BIN1 ON")
#                 self.setup_center_position_timer(self.bin1_left_addr, "BIN1", "center from right")
#         else:
#             self.position_update.emit("Advance pulse: CENTER requested but reed switch position unknown")

#     def control_no_position(self):
#         """No position requested - turn off both coils."""
#         if self.modbus_io and self.bin1_left_addr:
#             self.modbus_io.write_output(self.bin1_left_addr, False)
#             self.tag_manager.set_value(self.bin1_left_addr, False)
#         if self.modbus_io and self.bin2_right_addr:
#             self.modbus_io.write_output(self.bin2_right_addr, False)
#             self.tag_manager.set_value(self.bin2_right_addr, False)
#         self.position_update.emit("Advance pulse: No position requested - both coils OFF")

#     def setup_center_position_timer(self, coil_addr, coil_name, direction):
#         """Setup timer to monitor center position and turn off both coils."""
#         timer = CenterPositionTimer(coil_addr, coil_name, direction, self.tag_manager, self.modbus_io, self.reed_center_addr, self.bin1_left_addr, self.bin2_right_addr)
#         timer.position_reached.connect(lambda: self.on_center_position_reached(timer, coil_name, direction))
#         timer.start()
#         self.center_position_timers.append(timer)

#     def check_center_position_timers(self):
#         """Check and clean up center position timers."""
#         active_timers = []
#         for timer in self.center_position_timers:
#             if timer.is_running:
#                 active_timers.append(timer)
#             else:
#                 timer.deleteLater()
#         self.center_position_timers = active_timers

#     def on_center_position_reached(self, timer, coil_name, direction):
#         """Handle center position reached event."""
#         self.position_update.emit(f"Advance pulse: Both coils turned OFF - center position reached ({direction})")

# class CenterPositionTimer(QThread):
#     """Timer thread for monitoring center position."""
#     position_reached = pyqtSignal()

#     def __init__(self, coil_addr, coil_name, direction, tag_manager, modbus_io, reed_center_addr, bin1_left_addr=None, bin2_right_addr=None):
#         super().__init__()
#         self.coil_addr = coil_addr
#         self.coil_name = coil_name
#         self.direction = direction
#         self.tag_manager = tag_manager
#         self.modbus_io = modbus_io
#         self.reed_center_addr = reed_center_addr
#         self.bin1_left_addr = bin1_left_addr
#         self.bin2_right_addr = bin2_right_addr
#         self.is_running = False

#     def run(self):
#         """Monitor reed center switch and turn off both coils when reached."""
#         self.is_running = True
#         while self.is_running:
#             try:
#                 if self.reed_center_addr:
#                     reed_center = bool(self.tag_manager.get_value(self.reed_center_addr))
#                     if reed_center:
#                         # Center position reached - turn off BOTH coils immediately
#                         if self.modbus_io:
#                             # Turn off BIN1 (left coil)
#                             if hasattr(self, 'bin1_left_addr') and self.bin1_left_addr:
#                                 self.modbus_io.write_output(self.bin1_left_addr, False)
#                                 self.tag_manager.set_value(self.bin1_left_addr, False)
#                             # Turn off BIN2 (right coil)
#                             if hasattr(self, 'bin2_right_addr') and self.bin2_right_addr:
#                                 self.modbus_io.write_output(self.bin2_right_addr, False)
#                                 self.tag_manager.set_value(self.bin2_right_addr, False)
#                         self.position_reached.emit()
#                         break
#                 time.sleep(0.01)  # 10ms check interval
#             except Exception as e:
#                 print(f"Error in center position timer: {e}")
#                 break
#         self.is_running = False

#     def stop(self):
#         """Stop the timer."""
#         self.is_running = False


# --- Data from original Tkinter app ---
EQUIPMENT_LAYOUT = [
    {'name': 'Servo', 'position': (350, 350), 'tag': 20},  # SERVO FWD discrete input
    {'name': 'Cutter Cover', 'position': (70, 290), 'tag': 38},  # CUTTER COVER SENSOR
    {'name': 'Laser', 'position': (70, 60), 'tag': 43},  # LASER MARKING
    {'name': 'Camera', 'position': (70, 120), 'tag': 36},  # CAMERA RUN
    {'name': 'Color Sensor', 'position': (310, 60), 'tag': 39},  # COLOR SENSOR
    {'name': 'Label Tray Sensor', 'position': (100, 350), 'tag': 39},  # LABEL DETECTION COLLECTION TRAY SENSOR
    {'name': 'TESA Tape Sensor', 'position': (480, 60), 'tag': 37},  # TESA TAPE DETECTION SENSOR
]



class StatusIndicatorItem(QGraphicsItem):
    """A custom graphics item to display a status indicator circle and a label."""
    def __init__(self, name, tag_address, tag_manager, parent=None):
        super().__init__(parent)
        self.name = name
        self.tag_address = tag_address
        self.tag_manager = tag_manager
        self.radius = 15
        self.last_status = None

    def boundingRect(self):
        # Bounding rectangle includes the circle and text
        return QRectF(-self.radius, -self.radius, self.radius * 2 + 120, self.radius * 2)

    def paint(self, painter, option, widget):
        current_status = self.tag_manager.get_value(self.tag_address)
        
        # Check if status changed to trigger redraw
        if current_status != self.last_status:
            self.last_status = current_status
            # Force a redraw of the entire scene to update all indicators
            if self.scene():
                self.scene().update()

        if current_status is None:
            color = QColor('gray')
        elif current_status:
            color = QColor('green')
        else:
            color = QColor('red')

        painter.setBrush(QBrush(color))
        painter.setPen(Qt.black)
        painter.drawEllipse(QPointF(0, 0), self.radius, self.radius)

        font = QFont('Arial', 10)
        painter.setFont(font)
        painter.setPen(Qt.black)
        painter.drawText(QPointF(self.radius + 5, self.radius / 2 + 5), self.name)
        
    def update_status(self):
        """Force a redraw when called"""
        if self.scene():
            self.scene().update()

class LaserStatusIndicatorItem(QGraphicsItem):
    """A custom graphics item to display multiple laser status indicators with colored circles and text."""
    def __init__(self, tag_manager, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.radius = 8
        self.last_statuses = {}
        
        # Laser status tags and their positions relative to laser center
        self.laser_statuses = [
            {'name': 'Marking', 'tag': 41, 'pos': (0, -25), 'color_on': QColor('green'), 'color_off': QColor('red')},  # LASER MARKING
            {'name': 'Done', 'tag': 42, 'pos': (25, 0), 'color_on': QColor('blue'), 'color_off': QColor('gray')},     # LASER MARKING COMPLETE
            {'name': 'Error', 'tag': 43, 'pos': (0, 25), 'color_on': QColor('red'), 'color_off': QColor('green')},    # LASER CONTROLLER ERROR (inverted)
            {'name': 'Warning', 'tag': 44, 'pos': (-25, 0), 'color_on': QColor('orange'), 'color_off': QColor('green')}, # LASER CONTROLLER WARNING (inverted)
        ]

    def boundingRect(self):
        # Bounding rectangle includes all status indicators
        return QRectF(-35, -35, 70, 70)

    def paint(self, painter, option, widget):
        # Check if any status changed to trigger redraw
        current_statuses = {}
        for status in self.laser_statuses:
            try:
                value = self.tag_manager.get_value(status['tag'])
                current_statuses[status['tag']] = value
            except Exception:
                current_statuses[status['tag']] = None
        
        if current_statuses != self.last_statuses:
            self.last_statuses = current_statuses.copy()
            if self.scene():
                self.scene().update()

        # Draw each status indicator
        for status in self.laser_statuses:
            tag_value = current_statuses.get(status['tag'])
            
            # Determine color based on status
            if tag_value is None:
                color = QColor('gray')
            elif status['name'] in ['Error', 'Warning']:
                # For error and warning, True means error/warning (red/orange), False means OK (green)
                color = status['color_on'] if tag_value else status['color_off']
            else:
                # For marking and done, True means active (green/blue), False means inactive (red/gray)
                color = status['color_on'] if tag_value else status['color_off']

            # Draw circle
            painter.setBrush(QBrush(color))
            painter.setPen(Qt.black)
            x, y = status['pos']
            painter.drawEllipse(QPointF(x, y), self.radius, self.radius)

            # Draw text
            font = QFont('Arial', 7)
            painter.setFont(font)
            painter.setPen(Qt.black)
            text_x = x - 15
            text_y = y + self.radius + 12
            painter.drawText(QPointF(text_x, text_y), status['name'])
        
    def update_status(self):
        """Force a redraw when called"""
        if self.scene():
            self.scene().update()

# --- Main Plant Layout UI --- #

class PlantLayoutUIQt(QWidget):
    button_color_changed = pyqtSignal(str, str)
    def __init__(self, tag_manager, io_manager, auto_mode, servo_control, laser_control, camera_control, modbus_poller=None, modbus_io=None, parent=None, layout_image=LAYOUT_IMAGE, mes_client=None):
        print("[DEBUG] PlantLayoutUIQt __init__ called (VISIBLE)")
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.io_manager = io_manager
        self.auto_mode = auto_mode
        self.servo_control = servo_control
        self.laser_control = laser_control
        self.camera_control = camera_control
        self.settings = load_settings()
        io_settings = self.settings.get('io', {})
        modbus_settings = self.settings.get('modbus', {})
        self.modbus_poller = modbus_poller
        self.modbus_health = False
        self.modbus_io = modbus_io
        self.mes_client = mes_client  # Store MES client
        print(f"[DEBUG] PlantLayoutUIQt modbus_io: {self.modbus_io}")
        self.elements = []
        self.layout_image_path = layout_image
        # --- Interlock Bypass UI attributes (must be before init_ui) ---
        self.interlock_bypass_enabled = True
        self.bypass_interlocks_btn = QPushButton("Bypass Interlocks (Admin)")
        self.bypass_interlocks_btn.setStyleSheet('background-color: #c00; color: white; font-weight: bold;')
        self.bypass_interlocks_btn.clicked.connect(self._handle_bypass_interlocks)
        self.bypass_warning_label = QLabel("")
        self.bypass_warning_label.setStyleSheet('color: #fff; background: #c00; font-weight: bold; padding: 4px; border-radius: 4px;')
        self.bypass_timer = QTimer(self)
        self.bypass_timer.setSingleShot(True)
        self.bypass_timer.timeout.connect(self._auto_disable_bypass)
        self.bypass_timeout_seconds = 300  # 5 minutes

        try:
            self.tower_lamps2 = TowerLampControl(modbus_io=self.modbus_io, parent=self, allow_writes=True)
            # Set a safe default operation
            self.tower_lamps2.current_operation = "STOP"
            self.tower_lamps2.update_lamps()
        except Exception as e:
            # Fail-safe: if tower lamp widget cannot be created, continue without lamps
            self.tower_lamps2 = None
# cutters valueds===============?


        self.cutting_addr_fwd2 = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 128)
        self.cutting_addr_fwd_val2= bool(self.tag_manager.get_value(self.cutting_addr_fwd2))
        self.cutting_addr_rev2 = self.tag_manager.get_address_by_description('CUTTER REV OUT', 129)
        self.cutting_addr_rev_val2 = bool(self.tag_manager.get_value(self.cutting_addr_rev2))
        self.cutting_REED_DN2 = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 75)
        self.cutting_REED_DN_val2= bool(self.tag_manager.get_value(self.cutting_REED_DN2))

        self.cutting_addr_fwd3 = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 128)
        self.cutting_addr_fwd_val3= bool(self.tag_manager.get_value(self.cutting_addr_fwd3))
        self.cutting_addr_rev3 = self.tag_manager.get_address_by_description('CUTTER REV OUT', 129)
        self.cutting_addr_rev_val3 = bool(self.tag_manager.get_value(self.cutting_addr_rev3))
        self.cutting_REED_DN3 = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 75)
        self.cutting_REED_DN_val3= bool(self.tag_manager.get_value(self.cutting_REED_DN3))
         # ...existing code...
         # Example button
        self.button_color_changed.connect(self.set_manual_btn_color)
        # --- End Interlock Bypass UI attributes ---
        
        # --- Initialize Central Servo Status Manager (must be before init_ui) ---
        self.servo_status_manager = ServoStatusManager(servo_control)
        
        # Start central servo status update timer
        self.central_servo_timer = QTimer(self)
        self.central_servo_timer.timeout.connect(self.servo_status_manager.update_status)
        self.central_servo_timer.start(200)  # Update every 200ms
        
        # Subscribe to servo status updates
        self.servo_status_manager.add_subscriber(self._on_servo_status_update)
        
        self.init_ui()
        self._init_manual_marking_status_timer()  # Start status update timer for manual marking UI
        
        # Add timer to force scene updates for status indicators
        self.scene_update_timer = QTimer(self)
        self.scene_update_timer.timeout.connect(self._update_scene)
        self.scene_update_timer.start(500) # Update every 500ms for smoother updates
        
        # Add timer to check for tag changes and refresh indicators
        self.tag_check_timer = QTimer(self)
        self.tag_check_timer.timeout.connect(self._check_tag_changes)
        self.tag_check_timer.start(2000) # Check every 2 seconds
        self.last_tag_count = 0
        
        # --- Tower Lamp Blink Timer ---
        self.tower_lamp_blink_timer = QTimer(self)
        self.tower_lamp_blink_timer.timeout.connect(self._update_tower_lamp_blink)

        self.SUCTION_CYCLE_1_ON_TIMER = QTimer(self)
        self.SUCTION_CYCLE_1_ON_TIMER.timeout.connect(self.SUCTION_CYCLE_1_ON_FUNCTION)
        self.SUCTION_CYCLE_1_ON_TIMER.start(100)
        # self.tower_lamp_blink_timer.start(500)  # Update every 500ms for blinking
        
        self._connect_manual_controls()
        if self.modbus_poller:
            self.modbus_poller.start()
        self._connect_auto_mode_monitor()
        # --- Manual DO edge detection for hardware panel/manual mode ---
        self._manual_last_do_states = {}
        # Map DO descriptions to handler functions and button names
        # Using actual descriptions from tags.json where available


        # # --- Initialize Watchdog Heartbeat Timer ---
        # self.heartbeat_addresses = ['79', '111', '112', '92']  # SPARE_79, SPARE_111, SPARE_112, CAMERA ERROR RESET
        # self.heartbeat_timer = QTimer(self)
        # self.heartbeat_timer.timeout.connect(self._reset_watchdog)
        # self.heartbeat_timer.start(500)  # Reset watchdog every 1 second
        # self.heartbeat_state = False  # Toggle state for heartbeat








        self._manual_do_descriptions = {
            'SERVO ON': (self.handle_servo_on, "SERVO ON"),      # Available in tags.json
            'SERVO OFF': (self.handle_servo_off, "SERVO OFF"),     # Available in tags.json
            'LASER TRIGGER READY': (self.handle_laser_on, "LASER ON"),  # Available in tags.json
            'LASER MARKING': (self.handle_laser_off, "LASER OFF"),      # Available in tags.json
            'CUTTER CYL UP': (self.handle_cutter_up, "CUTTER CYL UP"),      # Available in tags.json
            'CUTTER CYL DN': (self.handle_cutter_down, "Cutter Cyl Up"),  # Available in tags.json
            # For descriptions not in tags.json, we'll use fallback addresses
            'SERVO RESET': (self.handle_servo_reset, "SERVO RESET"),
            'HOME POSITION': (self.handle_servo_home, "HOME POSITION"),
            'GUIDE ON': (self.handle_guide_on, "GUIDE ON"),
            'GUIDE OFF': (self.handle_guide_off, "GUIDE OFF"),
            'SERVO FWD': (self.handle_servo_fwd, "SERVO FWD"),
            'SERVO REV': (self.handle_servo_rev, "SERVO REV"),
            # 'TAPE CUT': (self.handle_tape_cut, "TAPE CUT"),
            'FUME ON': (self.handle_fume_on, "FUME ON"),
            'FUME OFF': (self.handle_fume_off, "FUME OFF"),
            'LIGHT ON': (self.handle_light_on, "LIGHT ON"),
            'LIGHT OFF': (self.handle_light_off, "LIGHT OFF"),
            'IONIZER ON': (self.handle_ionizer_on, "IONIZER ON"),
            'IONIZER OFF': (self.handle_ionizer_off, "IONIZER OFF"),
            'AC ON CMD': (self.handle_ac_on, "AC ON "),
            'AC OFF CMD': (self.handle_ac_off, "AC OFF "),
            # Advanced pulse position control
            'ADVANCE PULSE': (self.handle_advance_pulse_position, "ADVANCE PULSE"),
        }
        
        # Build the maps dynamically using get_address_by_description
        self._manual_do_map = {}
        self._manual_do_button_map = {}
        
        # Fallback addresses for descriptions not in tags.json
        fallback_addresses = {
            'SERVO RESET': 5,
            'HOME POSITION': 20,
            'GUIDE ON': 7,
            'GUIDE OFF': 8,
            'SERVO FWD': 20,
            'SERVO REV': 21,
            'TAPE CUT': 11,
            'FUME ON': 12,
            'FUME OFF': 13,
            'LIGHT ON': 14,
            'LIGHT OFF': 15,
            'IONIZER ON': 60,
            'IONIZER OFF': 61,
            'AC ON CMD': 120,
            'AC OFF CMD': 121,
            'ADVANCE PULSE': 57,
        }
        
        for description, (handler, button_name) in self._manual_do_descriptions.items():
            address = self.get_address_by_description(description)
            if address is not None:
                self._manual_do_map[address] = handler
                self._manual_do_button_map[address] = button_name
                print(f"[DEBUG] Mapped {description} -> address {address} -> {button_name}")
            elif description in fallback_addresses:
                # Use fallback address if description not found
                fallback_addr = fallback_addresses[description]
                self._manual_do_map[fallback_addr] = handler
                self._manual_do_button_map[fallback_addr] = button_name
                print(f"[DEBUG] Mapped {description} -> fallback address {fallback_addr} -> {button_name}")
            else:
                print(f"[WARNING] Could not find address for description: {description}")
        self._manual_do_timer = QTimer(self)
        self._manual_do_timer.timeout.connect(self._check_manual_do_triggers)
        self._manual_do_timer.start(200)  # Check every 200ms
        # Start 10ms reed/position control loop
        self._init_reed_position_control()
        # --- TimersPanel running time and stop reason logic ---
        self._auto_mode_running_time = 0.0
        self._manual_mode_running_time = 0.0
        self._total_running_time = 0.0
        self._troubleshoot_time = 0.0
        self._last_auto_mode_state = False
        self._last_manual_mode_state = False
        self._last_stopped_reason = "-"
        self._last_stopped_time = None
        # self._timers_update_timer = QTimer(self)
        # self._timers_update_timer.timeout.connect(self._update_timers_panel)
        # self._timers_update_timer.start(1000)  # Update every second
        # Bridge: listen to manual and auto panels for step/stop reasons
        try:
            if hasattr(self, 'manual_marking_live_panel') and self.manual_marking_live_panel:
                self.manual_marking_live_panel.currentStepChanged.connect(lambda s: self._on_mode_step_changed('manual', s))
                self.manual_marking_live_panel.current_step_status_signal.connect(lambda key, ok, msg: self._on_mode_step_status('manual', key, ok, msg))
                if hasattr(self.manual_marking_live_panel, 'cycleRunningChanged'):
                    self.manual_marking_live_panel.cycleRunningChanged.connect(lambda r: self._on_mode_running_changed('manual', r))
            if hasattr(self, 'mes_marking_panel') and self.mes_marking_panel:
                self.mes_marking_panel.currentStepChanged.connect(lambda s: self._on_mode_step_changed('auto', s))
                self.mes_marking_panel.current_step_status_signal.connect(lambda key, ok, msg: self._on_mode_step_status('auto', key, ok, msg))
                if hasattr(self.mes_marking_panel, 'cycleRunningChanged'):
                    self.mes_marking_panel.cycleRunningChanged.connect(lambda r: self._on_mode_running_changed('auto', r))
        except Exception:
            pass
        
        # Add timer to update manual mode status
        self._manual_mode_status_timer = QTimer(self)
        self._manual_mode_status_timer.timeout.connect(self._update_manual_mode_status)
        self._manual_mode_status_timer.start(1000)  # Update every second

        self._emergency_stop_status_timer = QTimer(self)
        self._emergency_stop_status_timer.timeout.connect(self._update_emergency_stop_status)
        self._emergency_stop_status_timer.start(50)  # Update every second


        # self.tower_lamp2_update_timer = QTimer(self)
        # self.tower_lamp2_update_timer.timeout.connect(self.tower_lamp2_update_mode_status)
        # # self.tower_lamp2_update_timer.start(500)  # Update every second
               
        # --- Initialize Advance Pulse Position Control Thread ---
        # self.advance_pulse_thread = AdvancePulsePositionThread(self.tag_manager, self.modbus_io, self)
        # self.advance_pulse_thread.setup_addresses(self)
        # self.advance_pulse_thread.position_update.connect(self.append_status_log)
        # self.advance_pulse_thread.error_signal.connect(self.append_status_log)
        # self.advance_pulse_thread.start()



        # --- Initialize Servo Tag Monitor Timer (Modified to use central status) ---
        # self.servo_auto_connect_timer = QTimer(self)
        # self.servo_auto_connect_timer.timeout.connect(self._servo_auto_connect)
        # self.servo_auto_connect_timer.start(500)  # Check every 100ms for responsive servo control
        
 

        # --- Initialize Servo Tag Monitor Timer (Modified to use central status) ---
        self.servo_tag_monitor_timer2 = QTimer(self)
        self.servo_tag_monitor_timer2.timeout.connect(self._check_servo_tags)
        # self.servo_tag_monitor_timer2.start(500)
          # Check every 100ms for responsive servo control
        QTimer.singleShot(10000, self._check_servo_tags_enabler)
        # --- Servo Auto-retry Settings ---
        self.servo_auto_retry_enabled = False
        
        # --- Servo Popup System ---
        self.servo_popup_queue = []
        self.servo_popup_active = False
        
        # --- Servo State Tracking ---
        self._last_servo_connection_popup_time = 0
        self._servo_popup_cooldown = 10  # seconds between same popup
        self._servo_functions_active = False  # Track if servo functions are being used
        
        # --- Laser State Tracking ---
        self._last_laser_connection_popup_time = 0
        
        # --- Laser Popup System ---
        self.laser_popup_queue = []
        self.laser_popup_active = False
        
        # --- Enhanced Cutting Mechanism Tracking ---
        self._cutting_position_verification_timer = None
        self._cutting_completion_timer = None
        self._target_cutting_position = None
        self._cutting_sequence_active = False



    
    # def _reset_watchdog(self):




    #     """Reset watchdog by toggling heartbeat addresses"""
    #     if not getattr(self, 'modbus_io', None):
    #         return
        
    #     try:
    #         # Toggle heartbeat state
    #         self.heartbeat_state = not self.heartbeat_state
            
    #         # Reset watchdog by writing to the specified addresses
    #         for address in self.heartbeat_addresses:
    #             try:
    #                 # Write the current heartbeat state to reset watchdog
    #                 self._heartbeat_write_coil(address, self.heartbeat_state)
    #                 print(f"[DEBUG] Watchdog reset - Address {address}: {self.heartbeat_state}")
    #             except Exception as e:
    #                 print(f"[ERROR] Failed to reset watchdog on address {address}: {e}")
                    
    #     except Exception as e:
    #         print(f"[ERROR] Watchdog reset failed: {e}")

    # def _heartbeat_write_coil(self, addr, value: bool):
    #     """Write a coil (Modbus) for heartbeat watchdog reset."""
    #     if addr is None or not getattr(self, 'modbus_io', None):
    #         return
    #     try:
    #         self.modbus_io.write_output(addr, bool(value))
    #     except Exception as e:
    #         try:
    #             self.append_status_log(f"[Heartbeat] write_output({addr},{value}) failed: {e}")
    #         except Exception:
    #             pass
    #     try:
    #         self.tag_manager.set_value(addr, bool(value))
    #     except Exception:
    #         pass
   


    def _check_servo_tags_enabler(self):
        pass
        # self.servo_tag_monitor_timer2.start(500)


    def _update_emergency_stop_status(self):
        health = self.modbus_poller.get_polling_health()
        if health:
            self.modbus_health = health.get('ok')
            if not health.get('ok'):
                return

        if self.modbus_health :
                panel_emg_input_addr = self.get_address_by_description('PANEL E SHOP', 54)
                opr_emg_input_addr = self.get_address_by_description('OPERATOR PANEL EMG STOP FEEDBACK', 50)
                panel_emg_ouput_addr = self.get_address_by_description('PANEL EMERGENCY STOP', 109)
                opr_emg_output_addr = self.get_address_by_description('BE EMERGENCY STOP', 107)        
        
        
                panel_emg_input_addr_value = bool(self.tag_manager.get_value(panel_emg_input_addr))
                opr_emg_input_addr_value = bool(self.tag_manager.get_value(opr_emg_input_addr))
                opr_emg_out_addr_value = bool(self.tag_manager.get_value(opr_emg_output_addr))
                panel_emg_out_addr_value = bool(self.tag_manager.get_value(panel_emg_ouput_addr))
        
                if not panel_emg_input_addr_value :
        
                    self.modbus_io.write_output(panel_emg_ouput_addr, True)
        
                else :  
                    if panel_emg_out_addr_value:
        
                       self.modbus_io.write_output(panel_emg_ouput_addr, False)
        
                if not opr_emg_input_addr_value:
                    self.modbus_io.write_output(opr_emg_output_addr, True)
                else:
                     if opr_emg_out_addr_value:
        
                        self.modbus_io.write_output(opr_emg_output_addr, False)
        
        


    # def _servo_auto_connect(self):
    #        try:
    #           if not self.servo_control.is_connected():
    #               self.servo_control.connect()
    #               QMessageBox.warning(self, "Servo Connection", "Servo is connected.") 
    #           else:
    #               QMessageBox.warning(self, "Servo Connection", "Servo is not connected. Please connect the servo.")       
    #        except Exception as e:
    #           self.append_status_log(f"Error in servo_auto_connect: {e}")

    
    
    
    
    def get_address_by_description(self, description, fallback_address=None):
        """
        Get tag address by description with fallback support.
        
        Args:
            description (str): The description to search for
            fallback_address: Address to return if description not found
            
        Returns:
            int/str: The address if found, fallback_address otherwise
        """
        try:
            address = self.tag_manager.get_address_by_description(description)
            if address is None:
                msg = f"Warning: Description '{description}' not found."
                if hasattr(self, 'append_status_log'):
                    self.append_status_log(msg)
                else:
                    print(msg)
                if fallback_address is not None:
                    msg2 = f"Using fallback address {fallback_address} for '{description}'"
                    if hasattr(self, 'append_status_log'):
                        self.append_status_log(msg2)
                    else:
                        print(msg2)
                    return fallback_address
                return None
            return address
        except Exception as e:
            msg = f"Exception in get_address_by_description('{description}'): {e}"
            if hasattr(self, 'append_status_log'):
                self.append_status_log(msg)
            else:
                print(msg)
            return None

    def _init_reed_position_control(self):
        """Resolve addresses once and start a 10 ms timer for reed/position control."""
        # Inputs (reed feedback)
        self._addr_reed_left   = self.get_address_by_description('REED LEFT FB', 52)
        self._addr_reed_right  = self.get_address_by_description('REED RIGHT FB', 51)
        self._addr_reed_center = self.get_address_by_description('REED CENTER FB', 53)

        # Inputs (position requests)
        self._addr_left_need  = self.get_address_by_description('LEFT POSITION NEED', 58)
        self._addr_right_need = self.get_address_by_description('RIGHT POSITION NEED', 59)

        # Outputs (coils)
        self._addr_bin1 = self.get_address_by_description('BIN1 SELECT', 103)  # LEFT coil
        self._addr_bin2 = self.get_address_by_description('BIN2 SELECT', 104)  # RIGHT coil

        # Internal state to limit repeat writes
        self._reed_bin1_on = False
        self._reed_bin2_on = False
        # Require release after center stop before accepting a new move command
        self._reed_block_until_release = False
        # Track if we are currently moving from a side toward center (side-to-side transit)
        self._reed_transit_active = False

        # Timer @ 10ms
        self._reed_timer = QTimer(self)
        self._reed_timer.setInterval(10)
        self._reed_timer.timeout.connect(self._reed_poll)
        self._reed_timer.start()

        # self._reed_timer_for_bin = QTimer(self)
        # self._reed_timer_for_bin.setInterval(10)
        # self._reed_timer_for_bin.timeout.connect(self._reed_poll_for_bin)
        # # self._reed_timer_for_bin.start()

    def _reed_write_coil(self, addr, value: bool):
        """Write a coil (Modbus) and mirror to tag_manager."""
        if addr is None or not getattr(self, 'modbus_io', None):
            return
        try:
            self.modbus_io.write_output(addr, bool(value))
        except Exception as e:
            try:
                self.append_status_log(f"[ReedCtrl] write_output({addr},{value}) failed: {e}")
            except Exception:
                pass
        try:
            self.tag_manager.set_value(addr, bool(value))
        except Exception:
            pass

    def _reed_stop_both(self):
        """Turn OFF both BIN coils."""
        if getattr(self, '_addr_bin1', None) is not None:
            self._reed_write_coil(self._addr_bin1, False)
        if getattr(self, '_addr_bin2', None) is not None:
            self._reed_write_coil(self._addr_bin2, False)
        self._reed_bin1_on = False
        self._reed_bin2_on = False

    def _reed_poll(self):
        manual_mode_addr = self.get_address_by_description('MANUAL', 16)
        auto_mode_addr = self.get_address_by_description('AUTO', 17)
        manual_mode_on = bool(self.tag_manager.get_value(manual_mode_addr))
        auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))

        if not manual_mode_on and auto_mode_on:
            return
        """10 ms loop: read inputs, decide BIN outputs, enforce immediate center stop."""
        # Guard
        if not getattr(self, 'tag_manager', None):
            return

        # Read reeds
        rl = bool(self.tag_manager.get_value(self._addr_reed_left))   if getattr(self, '_addr_reed_left', None)   is not None else False
        rr = bool(self.tag_manager.get_value(self._addr_reed_right))  if getattr(self, '_addr_reed_right', None)  is not None else False
        rc = bool(self.tag_manager.get_value(self._addr_reed_center)) if getattr(self, '_addr_reed_center', None) is not None else False

        # Read requests
        need_left  = bool(self.tag_manager.get_value(self._addr_left_need))  if getattr(self, '_addr_left_need', None)  is not None else False
        need_right = bool(self.tag_manager.get_value(self._addr_right_need)) if getattr(self, '_addr_right_need', None) is not None else False

        # Clear block once both requests are released
        if not need_left and not need_right:
             self._reed_block_until_release = False

        # Center active
        if rc:
            # If we arrived here during a side-to-side transit: stop and require release
            if self._reed_transit_active:
                self._reed_stop_both()
                self._reed_transit_active = False
                self._reed_block_until_release = True
                return
            # Idle at center: allow immediate command if not blocked (Left->BIN2, Right->BIN1)
            if not self._reed_block_until_release:
                if need_left:
                    self._reed_write_coil(self._addr_bin1, False)
                    self._reed_write_coil(self._addr_bin2, True)
                    self._reed_bin1_on = False
                    self._reed_bin2_on = True
                    return
                if need_right:
                    self._reed_write_coil(self._addr_bin2, False)
                    self._reed_write_coil(self._addr_bin1, True)
                    self._reed_bin1_on = True
                    self._reed_bin2_on = False
                    return
            # No command: ensure both off
            self._reed_stop_both()
            return

        # From RIGHT -> go LEFT => drive BIN2 until center (center stop handled above)
        if need_left and rr and not self._reed_bin2_on:
            self._reed_write_coil(self._addr_bin1, False)
            self._reed_write_coil(self._addr_bin2, True)
            self._reed_bin1_on = False
            self._reed_bin2_on = True
            self._reed_transit_active = True
            return

        # From LEFT -> go RIGHT => drive BIN1 until center
        if need_right and rl and not self._reed_bin1_on:
            self._reed_write_coil(self._addr_bin2, False)
            self._reed_write_coil(self._addr_bin1, True)
            self._reed_bin1_on = True
            self._reed_bin2_on = False
            self._reed_transit_active = True
            return

        # From CENTER -> go to requested side (center = no side reeds) only if not blocked
        if not rl and not rr and not self._reed_block_until_release:
            if need_left and not self._reed_bin1_on and not self._reed_bin2_on:
                self._reed_write_coil(self._addr_bin2, False)
                self._reed_write_coil(self._addr_bin1, True)
                self._reed_bin1_on = True
                self._reed_bin2_on = False
                return
            if need_right and not self._reed_bin1_on and not self._reed_bin2_on:
                self._reed_write_coil(self._addr_bin1, False)
                self._reed_write_coil(self._addr_bin2, True)
                self._reed_bin1_on = False
                self._reed_bin2_on = True
                return

        # Stop when target side reached (unless opposite is being requested)
        if self._reed_bin1_on and rl and not need_right:
            self._reed_stop_both()
            return
        if self._reed_bin2_on and rr and not need_left:
            self._reed_stop_both()
            return

        # If no demand, ensure both coils are off
        if not need_left and not need_right and (self._reed_bin1_on or self._reed_bin2_on):
            self._reed_stop_both()

    def _get_tower_lamp_addresses(self, lamp_num):
        """Return a dict of color:address for the given tower lamp number (1 or 2) using tag_manager descriptions."""
        color_map = ['red', 'amber', 'green', 'blue', 'white']
        desc_map = {
            1: [f'TOWER LAMP 1 {color.upper()}' for color in color_map],
            2: [f'TOWER LAMP 2 {color.upper()}' for color in color_map],
        }
        addresses = {}
        for color, desc in zip(color_map, desc_map[lamp_num]):
            addr = self.get_address_by_description(desc)
            addresses[color] = addr
        return addresses

    def _get_interlock_value(self, address):
        # Check per-interlock bypass from main window
        main_win = self.window()
        bypass_states = getattr(main_win, 'bypass_states', {})
        if bypass_states.get(address, False):
            return True  # Bypassed: treat as OK
        return self.tag_manager.get_value(address)

    def _emergency_interlock_active(self):
        # Use per-interlock bypass for EMERGENCY 1 and 2
        if self._get_interlock_value(27) or self._get_interlock_value(31):
            return True
        return False

    def _fault_reset_input_active(self):
        fault_reset_addr = self.get_address_by_description('FAULT RESET', 22)
        return bool(self.tag_manager.get_value(fault_reset_addr))

    def _interlocked_output_action(self, fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            if getattr(self, 'interlock_bypass_enabled', False):
                return fn(*args, **kwargs)
            if self._emergency_interlock_active():
                QMessageBox.critical(self, "Emergency Interlock", "Output actions are blocked: Emergency Stop is active!")
                return
            return fn(*args, **kwargs)
        return wrapper

    def _handle_fault_reset(self):
        alarm_manager = getattr(self.parent(), 'alarm_manager', None)
        if alarm_manager:
            for alarm in list(alarm_manager.active_alarms):
                alarm_manager.clear_alarm({'name': alarm['name']})
                alarm_manager.acknowledge_alarm(alarm['name'])
            QMessageBox.information(self, "Fault Reset", "All alarms have been cleared and acknowledged.")

    def _handle_emergency_relay_reset(self, address):
        if self.modbus_io:
            self.modbus_io.write_output(address, False)
            QMessageBox.information(self, "Emergency Relay Reset", f"Relay at address {address} has been reset (OFF).")

    def init_ui(self):
        print("[DEBUG] PlantLayoutUIQt init_ui called")
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(5, 5, 5, 5)
        main_layout.setSpacing(5)

        # --- Column 1: Timers, Interfaces, Interlocks, Label Counting ---
        left_col = QVBoxLayout()
        left_col.setSpacing(8)
        self.timers_panel = TimersPanel()
        # left_col.addWidget(self.timers_panel)
        self.interface_panel = InterfacePanel()
        left_col.addWidget(self.interface_panel)
        self.interlocks_panel = InterlocksPanel()
        left_col.addWidget(self.interlocks_panel)
        # Remove bypass button and warning label from left_col
        # left_col.addWidget(self.bypass_interlocks_btn)
        # left_col.addWidget(self.bypass_warning_label)
        # Ensure interlock_mappings is defined
        self.interlock_mappings = {
            'TESA TAPE DETECTION SENSOR': 36,
            'CUTTER COVER SENSOR': 38,
            'HOME POSITION': 20,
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
        }
        left_col.addStretch()
        left_col_frame = QFrame()
        left_col_frame.setLayout(left_col)
        left_col_frame.setFixedWidth(300)
        left_col_frame.setStyleSheet("background: #181818; border-radius: 5px;")
        main_layout.addWidget(left_col_frame)

        # --- Column 2: Labels and status circles (doors, surge, etc.) ---
        status_col = QVBoxLayout()
        status_col.setSpacing(4)  # Reduced spacing
        status_col.setContentsMargins(5, 5, 5, 5)  # Smaller margins
        status_col_title = QLabel("<b>Inputs/Status</b>")
        status_col_title.setStyleSheet("color: #eee; font-size: 10px; margin-bottom: 2px;")  # Smaller font
        status_col.addWidget(status_col_title)
        self.status_circle_widgets = []
        self.status_circle_tag_map = [
            ("DOOR LOCK", None),
            ("SURGE ARRESTER", None),
            ("CONTROLLER AC", None),
            ("UPS POWER", None),
            ("IPC", None),
            ("FUME EXTRACTOR", None),
            ("SMOKE DETECTOR", None),
            ("TESA TAPE", None),
            ("SERVO", None),
            ("LASER", None),
            ("CAMERA", None),
            ("COLOR SENSOR", None),
            ("LABEL DETECTION", None),
            ("CUTTER COVER", None),
            ("BIOMETRIC", None),
            ("LASER TRIGGER", None),
            ("LASER MARKING", None),
            ("LASER ERROR", None),
            ("CAMERA ERROR", None),
            ("CAMERA RUN", None),
            ("COLLECTION TRAY", None),
            ("COVER SENSOR", None),
        ]
        # Dynamically assign addresses from tags.json using tag_manager
        tags = self.tag_manager.list_tags()
        updated_map = []
        for label, _ in self.status_circle_tag_map:
            tag_addr = None
            tag_desc = None
            tag_serial = None
            for idx, tag in enumerate(tags):
                tag_desc = tag.get('description', '')
                if tag_desc is not None:
                    tag_desc = (tag_desc or '').upper()
                tag_addr = tag['address']
                tag_serial = idx + 1
                break
            updated_map.append((label, tag_addr, tag_desc, tag_serial))
        self.status_circle_tag_map = updated_map
        
        # Create two-column layout for status indicators
        status_grid = QHBoxLayout()
        left_col = QVBoxLayout()
        right_col = QVBoxLayout()
        
        # Split status indicators into two columns
        mid_point = len(self.status_circle_tag_map) // 2
        for i, (label, tag_addr, tag_desc, tag_serial) in enumerate(self.status_circle_tag_map):
            w = QLabel()
            w.setStyleSheet("color: #ccc; font-size: 9px;")  # Smaller font
            if tag_desc and tag_serial:
                w.setText(f"{tag_serial:03d}. {tag_desc}")
            else:
                w.setText(f"{label}: ?")
            w.setFixedHeight(15)  # Fixed height for compact display
            self.status_circle_widgets.append((w, tag_addr, label))
            if i < mid_point:
                left_col.addWidget(w)
            else:
                right_col.addWidget(w)
        
        status_grid.addLayout(left_col)
        status_grid.addLayout(right_col)
        status_col.addLayout(status_grid)
        
        status_col_frame = QFrame()
        status_col_frame.setLayout(status_col)
        status_col_frame.setFixedWidth(300)
        status_col_frame.setFixedHeight(200)  # Fixed height to make it compact
        status_col_frame.setStyleSheet("background: #232323; border-radius: 5px;")
        #main_layout.addWidget(status_col_frame)

        # # --- Column 3: System Health (top), Plant Layout (center), Extra Buttons (bottom) ---
        # center_col = QVBoxLayout()
        # center_col.setSpacing(8)
        # # Modbus Status at top
        # self.modbus_status_label = QLabel('Modbus: Unknown')
        # self.modbus_status_label.setFont(QFont('Segoe UI', 11, QFont.Bold))
        # self.modbus_status_label.setStyleSheet('color: gray; padding: 4px;')
        # center_col.addWidget(self.modbus_status_label)

        # self.step_reset_btn = QPushButton("Step Reset")
        # self.step_reset_btn.setStyleSheet("font-size: 14px; background: orange; color: white; font-weight: bold; border-radius: 6px; padding: 6px 18px;")
        # self.step_reset_btn.setVisible(True)  # Hide initially - only show when fault occurs
        # # self.step_reset_btn.clicked.connect(self.manual_marking_live_panel.on_step_reset_clicked)
        # center_col.addWidget(self.step_reset_btn, alignment=Qt.AlignRight)
        # # Auto Mode Heading below Modbus status
        # self.auto_mode_heading = QLabel("AUTO OFF")
        # self.auto_mode_heading.setFont(QFont('Arial', 16, QFont.Bold))
        # self.auto_mode_heading.setStyleSheet("color: red;")
        # self.auto_mode_heading.setAlignment(Qt.AlignCenter)
        # center_col.addWidget(self.auto_mode_heading)
        
        # # Manual Mode Status Label
        # self.manual_mode_status_label = QLabel("Manual Mode: OFF")
        # self.manual_mode_status_label.setFont(QFont('Arial', 12, QFont.Bold))
        # self.manual_mode_status_label.setStyleSheet("color: red; padding: 4px;")
        # self.manual_mode_status_label.setAlignment(Qt.AlignCenter)
        # center_col.addWidget(self.manual_mode_status_label)
        # # System Health below Auto Mode Heading
        # self.health_panel = SystemHealthPanel()
        # center_col.addWidget(self.health_panel)

        # --- Column 3: System Health (top), Plant Layout (center), Extra Buttons (bottom) ---
        center_col = QVBoxLayout()
        center_col.setSpacing(0)
        center_col.setContentsMargins(0,0,0,0)
        # center_col.

        # Modbus Status at top
        header_widget = QWidget()
        header_widget.setStyleSheet("background-color: White;")
        header_top1 = QHBoxLayout(header_widget)
        header_top1.setContentsMargins(0,0,0,0)

        header_top2 = QHBoxLayout()
        self.modbus_status_label = QLabel('Modbus: Unknown')
        self.modbus_status_label.setFont(QFont('Segoe UI', 11, QFont.Bold))
        self.modbus_status_label.setStyleSheet('color: gray; padding: 4px;')
        header_top1.addWidget(self.modbus_status_label)

        self.srvo_con_status_label = QLabel('Servo Connection: Unknown')
        self.srvo_con_status_label.setFont(QFont('Segoe UI', 11, QFont.Bold))
        self.srvo_con_status_label.setStyleSheet('color: gray; padding: 4px;')
        header_top1.addWidget(self.srvo_con_status_label)

        self.servo_on__status_label = QLabel('Servo ON/OFF: Unknown')
        self.servo_on__status_label.setFont(QFont('Segoe UI', 11, QFont.Bold))
        self.servo_on__status_label.setStyleSheet('color: gray; padding: 4px;')
        header_top1.addWidget(self.servo_on__status_label)

        self.servo_state_status_label = QLabel('Servo State: Unknown')
        self.servo_state_status_label.setFont(QFont('Segoe UI', 11, QFont.Bold))
        self.servo_state_status_label.setStyleSheet('color: gray; padding: 4px;')
        header_top1.addWidget(self.servo_state_status_label)

        self.step_reset_btn = QPushButton("Step Reset")
        self.step_reset_btn.setStyleSheet("font-size: 14px; background: orange; color: white; font-weight: bold; border-radius: 6px; padding: 6px 18px;")
        self.step_reset_btn.setVisible(True)  # Hide initially - only show when fault occurs
        # self.step_reset_btn.clicked.connect(self.manual_marking_live_panel.on_step_reset_clicked)
        header_top2.addWidget(self.step_reset_btn, alignment=Qt.AlignRight)
        # Auto Mode Heading below Modbus status
        self.auto_mode_heading = QLabel("AUTO OFF")
        self.auto_mode_heading.setFont(QFont('Arial', 16, QFont.Bold))
        self.auto_mode_heading.setStyleSheet("color: red;")
        self.auto_mode_heading.setAlignment(Qt.AlignCenter)
        header_top2.addWidget(self.auto_mode_heading)
        
        # Manual Mode Status Label
        self.manual_mode_status_label = QLabel("Manual Mode: OFF")
        self.manual_mode_status_label.setFont(QFont('Arial', 12, QFont.Bold))
        self.manual_mode_status_label.setStyleSheet("color: red; padding: 4px;")
        self.manual_mode_status_label.setAlignment(Qt.AlignCenter)
        header_top2.addWidget(self.manual_mode_status_label)
        # System Health below Auto Mode Heading
        self.health_panel = SystemHealthPanel()
        center_col.addWidget(header_widget)
        center_col.addLayout(header_top2)
        center_col.addWidget(self.health_panel)
 



        # Plant layout area
        self.scene = QGraphicsScene()
        self.scene.setBackgroundBrush(QColor("#f4f6fb"))
        import os
        if os.path.exists(self.layout_image_path):
            pixmap = QPixmap(self.layout_image_path)
            self.bg_pixmap_item = self.scene.addPixmap(pixmap)
            self.bg_pixmap_item.setZValue(-100)
        # --- Tower Lamp Indicators (2 stacks, 5 colors each) ---
        lamp1_addresses = self._get_tower_lamp_addresses(1)
        self.tower_lamp1_indicator = TowerLampIndicatorItem(
            self.tag_manager,
            addresses=lamp1_addresses
        )
        self.tower_lamp1_indicator.setPos(750, 50)  # Adjust as needed
        self.scene.addItem(self.tower_lamp1_indicator)
        lamp2_addresses = self._get_tower_lamp_addresses(2)
        self.tower_lamp2_indicator = TowerLampIndicatorItem(
            self.tag_manager,
            addresses=lamp2_addresses
        )
        self.tower_lamp2_indicator.setPos(800, 50)  # Adjust as needed (right of lamp 1)
        self.scene.addItem(self.tower_lamp2_indicator)
        
        # --- Laser Status Indicators ---
        self.laser_status_indicator = LaserStatusIndicatorItem(self.tag_manager)
        self.laser_status_indicator.setPos(70, 60)  # Position at laser location
        self.scene.addItem(self.laser_status_indicator)

        # Create text item
        self.tower_head = QGraphicsTextItem("Tower lamp")
        self.tower_head.setDefaultTextColor(Qt.green)  # Text color
        
        # Set font (size + bold)
        font = QFont()
        font.setPointSize(14)
        font.setBold(True)
        self.tower_head.setFont(font)
        
        # Estimate text width/height (approximate)
        text_width = len("Tower lamp") * 15  # Adjust multiplier as needed
        text_height = 30  # Approximate height
        
        # Create a background rectangle
        bg_rect = QGraphicsRectItem(QRectF(0, 0, text_width, text_height))
        bg_rect.setBrush(QBrush(QColor(40, 10, 50)))  # Dark gray background
        bg_rect.setPos(750, 10)  # Same position as text
        
        # Make text a child of the rectangle (so they move together)
        self.tower_head.setParentItem(bg_rect)

        self.tower_head.setPos(5, 2)  # Small offset inside the rectangle
        
        # Add to scene
        self.scene.addItem(bg_rect)

        self.view = QGraphicsView(self.scene)
        self.view.setRenderHint(QPainter.Antialiasing)
        center_col.addWidget(self.view, 1)



        # --- Extra Buttons below plant area --------------------------------------
        self.extra_buttons_layout = QHBoxLayout()
        # Auto Mode Button
        self.auto_mode_btn = QPushButton('Start Auto Mode')
        self.auto_mode_btn.setStyleSheet('background-color: green; color: white; font-weight: bold;')
        # self.extra_buttons_layout.addWidget(self.auto_mode_btn)
        # Connect Start Auto Mode button to toggle_auto_mode
        self.auto_mode_btn.clicked.connect(self.toggle_auto_mode)  # Clicking toggles auto mode
        # Emergency Stop (BE)
        self.emg_stop_be_btn = QPushButton('Emergency Stop (BE): OFF')
        self.emg_stop_be_btn.setStyleSheet('background-color: red; color: white; font-weight: bold;')
        self.emg_stop_be_btn.clicked.connect(lambda: self._toggle_output_coil(77, 'Emergency Stop (BE)'))
        self.extra_buttons_layout.addWidget(self.emg_stop_be_btn)
        # Emergency Stop (PANEL)
        self.emg_stop_panel_btn = QPushButton('Emergency Stop (PANEL): OFF')
        self.emg_stop_panel_btn.setStyleSheet('background-color: red; color: white; font-weight: bold;')
        self.emg_stop_panel_btn.clicked.connect(lambda: self._toggle_output_coil(78, 'Emergency Stop (PANEL)'))
        self.extra_buttons_layout.addWidget(self.emg_stop_panel_btn)

        # Add extra buttons layout to center_col
        # center_col.addLayout(self.extra_buttons_layout)
        # --- Status Log and Auto Mode Monitor at bottom of center column ---
        logs_row = QHBoxLayout()
        # Status Log (narrower)
        self.status_log = QTextEdit()
        self.status_log.setReadOnly(True)
        self.status_log.setFixedHeight(80)
        self.status_log.setFixedWidth(320)
        self.status_log.setStyleSheet('background-color: #222; color: #eee; font-size: 11px; border-radius: 4px; padding: 4px;')
        logs_row.addWidget(self.status_log)
        # Auto Mode Monitor (wider)
        auto_monitor_col = QVBoxLayout()
        self.auto_monitor_label = QLabel('<b>Auto Mode Monitor</b>')
        self.auto_monitor_label.setStyleSheet('color: #90ee90; font-size: 12px;')
        auto_monitor_col.addWidget(self.auto_monitor_label)
        self.auto_mode_monitor = QTextEdit()
        self.auto_mode_monitor.setReadOnly(True)
        self.auto_mode_monitor.setFixedHeight(80)
        self.auto_mode_monitor.setStyleSheet('background-color: #181818; color: #90ee90; font-size: 11px; border-radius: 4px; padding: 4px;')
        auto_monitor_col.addWidget(self.auto_mode_monitor)
        logs_row.addLayout(auto_monitor_col, 1)
        center_col.addLayout(logs_row)
        center_col_frame = QFrame()
        center_col_frame.setLayout(center_col)
        main_layout.addWidget(center_col_frame, 1)

        # --- Column 4: Manual Control Panel ---
        self.right_panel = self.create_right_panel()
        # main_layout.addWidget(self.right_panel)

        # --- Column 5: Manual VIN Marking Section ---
        # Only the new, automatic, status-driven ManualMarkingLivePanel
        self.manual_marking_live_panel = VINMarkingLivePanel(
            self,
            self.tag_manager,
            self.laser_control,
            self.servo_control,
            self.camera_control,
            self.modbus_io,
            mes_client=getattr(self, 'mes_client', None),
            modbus_poller = self.modbus_poller
        )
        
        self.manual_marking_scroll = QScrollArea()
        self.manual_marking_scroll.setWidgetResizable(True)
        self.manual_marking_scroll.setWidget(self.manual_marking_live_panel)
        self.step_reset_btn.clicked.connect(self.manual_marking_live_panel.on_step_reset_clicked)
        # --- Add tab widget for manual marking and future tabs ---
        self.manual_tab_widget = QTabWidget()
        self.manual_tab_widget.setContentsMargins(0,0,0,0)
        self.manual_tab_widget.setStyleSheet("QTabWidget::pane { border: none;}")


        # self.step_reset_btn = QPushButton("Step Reset")
        # self.step_reset_btn.setStyleSheet("font-size: 14px; background: orange; color: white; font-weight: bold; border-radius: 6px; padding: 6px 18px;")
        # self.step_reset_btn.setVisible(True)  # Hide initially - only show when fault occurs
        
        # center_col.addWidget(self.step_reset_btn, alignment=Qt.AlignRight)

        # self.manual_tab_widget =QSplitter(Qt.Horizontal)


        # Ensure tab labels are fully visible and scroll when many tabs
        try:
            self.manual_tab_widget.setUsesScrollButtons(True)
            self.manual_tab_widget.setMovable(True)
            if self.manual_tab_widget.tabBar():
                self.manual_tab_widget.tabBar().setElideMode(Qt.ElideNone)
                self.manual_tab_widget.tabBar().setExpanding(True)
        except Exception:
            pass
        self.manual_tab_widget.addTab(self.manual_marking_scroll, "Vin Marking")
        self.manual_tab_widget.addTab(self.right_panel, "Manual Mode")
        
        # --- Add Servo Monitor Tab ---
        self.servo_monitor_tab = ServoMonitorTabQt(self.servo_status_manager, self.tag_manager, self.servo_control, self.modbus_io, self, modbus_poller = self.modbus_poller)
        self.manual_tab_widget.addTab(self.servo_monitor_tab, "Servo Monitor")
      
        # self.manual_tab_widget.setStretchFactor(0, 3)
        # self.manual_tab_widget.setStretchFactor(1, 2)
        # self.manual_tab_widget.setHandleWidth(6)
        # try:
        #     self.manual_tab_widget.setCollapsible(0, False)
        #     self.manual_tab_widget.setCollapsible(1, False)
        # except Exception:
        #     pass
        # try:
        #     self.manual_tab_widget.setSizes([400, 700])
        # except Exception:
        #     pass
        self.manual_tab_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)        
        # --- Add Manual Control Tab ---
        # self.manual_control_tab = ManualControlTabQt(self, self.tag_manager, self.laser_control, self.servo_control, self.camera_control, self.modbus_io)
        # self.manual_tab_widget.addTab(self.manual_control_tab, "Manual Control")

        # (Optional: add more tabs here, e.g. self.manual_tab_widget.addTab(QWidget(), "Other Tab"))
        main_layout.addWidget(self.manual_tab_widget)
        


        # Timers for updating status circles and health panel
        self.status_circle_timer = QTimer(self)
        self.status_circle_timer.timeout.connect(self._update_status_circles)
        self.status_circle_timer.start(1000)
        self.health_update_timer = QTimer(self)
        self.health_update_timer.timeout.connect(self._update_system_health)
        self.health_update_timer.start(1000)

        # Add timer to update interface and interlock panels
        self.interface_update_timer = QTimer(self)
        self.interface_update_timer.timeout.connect(self._update_interface_and_interlocks)
        self.interface_update_timer.start(1000)  # Update every second
        print("[DEBUG] interface_update_timer set up and started")  # DEBUG

        # Force an initial update
        self._update_interface_and_interlocks()
        manual_layout = QFormLayout()
        # Add checkbox for laser status check method (aligned with old UI concept)
        self.laser_status_check_by_tag = True
        self.laser_status_check_checkbox = QCheckBox("Use tag-based laser status check (Manual)")
        self.laser_status_check_checkbox.setChecked(True)
        def on_laser_status_check_changed(state):
            self.laser_status_check_by_tag = bool(state)
        self.laser_status_check_checkbox.stateChanged.connect(on_laser_status_check_changed)


        # --- Job Number Check UI Section ---
        self.job_number_check_btn = QPushButton('Send Job Number Check')
        self.job_number_check_btn.setEnabled(True)
        self.job_number_check_status = QTextEdit('Pending')
        self.job_number_check_status.setReadOnly(True)
        self.job_number_check_status.setLineWrapMode(QTextEdit.WidgetWidth)
        self.job_number_check_status.setFixedHeight(32)
        self.job_number_check_status.setStyleSheet('color: orange; font-weight: bold; background: #222;')
        job_number_check_row = QWidget()
        job_number_check_layout = QHBoxLayout(job_number_check_row)
        job_number_check_layout.setContentsMargins(0,0,0,0)
        job_number_check_layout.addWidget(self.job_number_check_btn)
        job_number_check_layout.addWidget(self.job_number_check_status)
        manual_layout.addRow('Job Number Check:', job_number_check_row)
        # Handler for job number check button
        def handle_job_number_check():
            vin = self.vin_input.text().strip()
            if not vin:
                self.job_number_check_status.setPlainText('No VIN')
                return
            try:
                # Use the same MES/model/label config lookup as full WX logic
                conn_str = get_sqlserver_conn_str()
                conn = pyodbc.connect(conn_str, autocommit=True)
                c = conn.cursor()
                c.execute("SELECT * FROM mes_data WHERE vin=? ORDER BY id DESC", (vin,))
                row = c.fetchone()
                if not row:
                    self.job_number_check_status.setPlainText('VIN not found')
                    conn.close()
                    return
                col_names = [desc[0] for desc in c.description]
                mes_row = dict(zip(col_names, row))
                model = mes_row.get('model_name', '').strip()
                try:
                    with open('label_design_config.json', 'r') as f:
                        label_designs = json.load(f)
                except Exception:
                    label_designs = []
                label_cfg = next((d for d in label_designs if d.get('label_name','').strip().lower() == model.lower()), None)
                if not label_cfg:
                    self.job_number_check_status.setPlainText('No label design for model')
                    conn.close()
                    return
                job_number = str(label_cfg.get('job_number','')).zfill(4)
               
                self.laser_control
                #laser_control =  getattr(main_win, 'laser_control', None)
                if not self.laser_control:
                    self.job_number_check_status.setPlainText('No laser control')
                    conn.close()
                    return
                # Send WX,JOBNO
                job_check_wx = f"WX,Job={job_number}\r"
                print(job_check_wx)
                success, response = self.laser_control._send_raw(job_check_wx.encode())
                if not success:
                    self.job_number_check_status.setPlainText(f'Error sending {job_check_wx}: {response.decode(errors="ignore")[:40]}')
                    conn.close()
                    return
                # Send RX,JOBNO
                job_check_rx = f"RX,JobNo\r"
                success, response = self.laser_control._send_raw(job_check_rx.encode())
                rx_text = response.decode(errors='ignore') if isinstance(response, bytes) else str(response)
                self.job_number_check_status.setPlainText(rx_text)
                if job_number in rx_text:
                    self.job_number_check_status.setStyleSheet('color: green; font-weight: bold; background: #222;')
                    # Enable Send step
                    #self.step_controls['Send']['button'].setEnabled(True)
                else:
                    self.job_number_check_status.setStyleSheet('color: red; font-weight: bold; background: #222;')
                #self.step_controls['Send']['button'].setEnabled(False)
                conn.close()
            except Exception as e:
                self.job_number_check_status.setPlainText(f'Error: {e}')
                #self.step_controls['Send']['button'].setEnabled(False)
        self.job_number_check_btn.clicked.connect(handle_job_number_check)
        # Initially disable Send step until job number check passes
        #self.step_controls['Send']['button'].setEnabled(False)

        # --- Additional Manual Marking Controls (custom for Hyundai logic) ---
        # TESA Tape and Color Sensor Status Rectangles
        tesa_status_row = QWidget()
        tesa_status_layout = QHBoxLayout(tesa_status_row)
        tesa_status_layout.setContentsMargins(0,0,0,0)
        self.tesa_status_rect = QLabel('TESA Tape')
        self.tesa_status_rect.setFixedSize(120, 24)
        self.tesa_status_rect.setAlignment(Qt.AlignCenter)
        self.tesa_status_rect.setStyleSheet('background: #888; color: white; border-radius: 6px;')
        self.color_sensor_status_rect = QLabel('Color Sensor')
        self.color_sensor_status_rect.setFixedSize(120, 24)
        self.color_sensor_status_rect.setAlignment(Qt.AlignCenter)
        self.color_sensor_status_rect.setStyleSheet('background: #888; color: white; border-radius: 6px;')
        tesa_status_layout.addWidget(self.tesa_status_rect)
        tesa_status_layout.addWidget(self.color_sensor_status_rect)
        manual_layout.addRow('Sensors:', tesa_status_row)

        # Camera Program Change Button and Status
        camera_prog_row = QWidget()
        camera_prog_layout = QHBoxLayout(camera_prog_row)
        camera_prog_layout.setContentsMargins(0,0,0,0)
        self.camera_prog_btn = QPushButton('Change Camera Program')
        self.camera_prog_btn.setStyleSheet('background: #0090ff; color: white; font-weight: bold;')
        self.camera_prog_btn.clicked.connect(self.handle_camera_program_change)
        self.camera_prog_status = QLabel('Pending')
        self.camera_prog_status.setFixedWidth(80)
        self.camera_prog_status.setStyleSheet('color: orange; background: #222; border-radius: 4px; padding: 2px;')
        camera_prog_layout.addWidget(self.camera_prog_btn)
        camera_prog_layout.addWidget(self.camera_prog_status)
        manual_layout.addRow('Camera Program:', camera_prog_row)

        # Label Check Button and Status
        label_check_row = QWidget()
        label_check_layout = QHBoxLayout(label_check_row)
        label_check_layout.setContentsMargins(0,0,0,0)
        self.label_check_btn = QPushButton('Label Check')
        self.label_check_btn.setStyleSheet('background: #0090ff; color: white; font-weight: bold;')
        self.label_check_btn.clicked.connect(self.handle_label_check)
        self.label_check_status = QLabel('Pending')
        self.label_check_status.setFixedWidth(80)
        self.label_check_status.setStyleSheet('color: orange; background: #222; border-radius: 4px; padding: 2px;')
        label_check_layout.addWidget(self.label_check_btn)
        label_check_layout.addWidget(self.label_check_status)
        manual_layout.addRow('Label Check:', label_check_row)

        # Laser Ready Status Rectangle and selection
        laser_ready_row = QWidget()
        laser_ready_layout = QHBoxLayout(laser_ready_row)
        laser_ready_layout.setContentsMargins(0,0,0,0)
        self.laser_ready_rect = QLabel('Laser Ready')
        self.laser_ready_rect.setFixedSize(80, 24)
        self.laser_ready_rect.setAlignment(Qt.AlignCenter)
        self.laser_ready_rect.setStyleSheet('background: #888; color: white; border-radius: 6px;')
        self.laser_ready_by_tag_checkbox = QCheckBox('Check by Tag')
        self.laser_ready_by_cmd_checkbox = QCheckBox('Check by Command')
        self.laser_ready_by_tag_checkbox.setChecked(True)
        laser_ready_layout.addWidget(self.laser_ready_rect)
        laser_ready_layout.addWidget(self.laser_ready_by_tag_checkbox)
        laser_ready_layout.addWidget(self.laser_ready_by_cmd_checkbox)
        manual_layout.addRow('Laser Ready:', laser_ready_row)

        # Laser Error Status Rectangle
        laser_error_row = QWidget()
        laser_error_layout = QHBoxLayout(laser_error_row)
        laser_error_layout.setContentsMargins(0,0,0,0)
        self.laser_error_rect = QLabel('Laser Error')
        self.laser_error_rect.setFixedSize(80, 24)
        self.laser_error_rect.setAlignment(Qt.AlignCenter)
        self.laser_error_rect.setStyleSheet('background: #888; color: white; border-radius: 6px;')
        self.laser_error_by_tag_checkbox = QCheckBox('Check by Tag')
        self.laser_error_by_cmd_checkbox = QCheckBox('Check by Command')
        self.laser_error_by_tag_checkbox.setChecked(True)
        laser_error_layout.addWidget(self.laser_error_rect)
        laser_error_layout.addWidget(self.laser_error_by_tag_checkbox)
        laser_error_layout.addWidget(self.laser_error_by_cmd_checkbox)
        manual_layout.addRow('Laser Error:', laser_error_row)

        # Laser Error Reset Button
        self.laser_error_reset_btn = QPushButton('Reset Laser Error')
        self.laser_error_reset_btn.setStyleSheet('background: #ff6600; color: white; font-weight: bold;')
        self.laser_error_reset_btn.clicked.connect(self.handle_laser_error_reset)
        # manual_layout.addRow('Laser Error Reset:', self.laser_error_reset_btn)

        # Marking Trigger Button and Status, with tag/string selection
        marking_trigger_row = QWidget()
        marking_trigger_layout = QHBoxLayout(marking_trigger_row)
        marking_trigger_layout.setContentsMargins(0,0,0,0)
        self.marking_trigger_btn = QPushButton('Trigger Marking')
        self.marking_trigger_btn.setStyleSheet('background: #0090ff; color: white; font-weight: bold;')
        self.marking_trigger_btn.clicked.connect(self.handle_marking_trigger)
        self.marking_trigger_status = QLabel('Pending')
        self.marking_trigger_status.setFixedWidth(80)
        self.marking_trigger_status.setStyleSheet('color: orange; background: #222; border-radius: 4px; padding: 2px;')
        self.marking_trigger_by_tag_checkbox = QCheckBox('By Tag')
        self.marking_trigger_by_cmd_checkbox = QCheckBox('By String')
        self.marking_trigger_by_tag_checkbox.setChecked(True)
        marking_trigger_layout.addWidget(self.marking_trigger_btn)
        marking_trigger_layout.addWidget(self.marking_trigger_status)
        marking_trigger_layout.addWidget(self.marking_trigger_by_tag_checkbox)
        marking_trigger_layout.addWidget(self.marking_trigger_by_cmd_checkbox)
        manual_layout.addRow('Marking Trigger:', marking_trigger_row)

        # Servo Move Button, Status, and Position
        servo_move_row = QWidget()
        servo_move_layout = QHBoxLayout(servo_move_row)
        servo_move_layout.setContentsMargins(0,0,0,0)
        self.servo_move_btn = QPushButton('Move Servo')
        self.servo_move_btn.setStyleSheet('background: #0090ff; color: white; font-weight: bold;')
        self.servo_move_btn.clicked.connect(self.handle_servo_move)
        self.servo_move_status = QLabel('Pending')
        self.servo_move_status.setFixedWidth(80)
        self.servo_move_status.setStyleSheet('color: orange; background: #222; border-radius: 4px; padding: 2px;')
        self.servo_position_label = QLabel('Pos: ---')
        self.servo_position_label.setFixedWidth(80)
        self.servo_position_label.setStyleSheet('color: #eee; background: #222; border-radius: 4px; padding: 2px;')
        servo_move_layout.addWidget(self.servo_move_btn)
        servo_move_layout.addWidget(self.servo_move_status)
        servo_move_layout.addWidget(self.servo_position_label)
        manual_layout.addRow('Servo Move:', servo_move_row)

        # Cutting Button and Status
        cutting_row = QWidget()
        cutting_layout = QHBoxLayout(cutting_row)
        cutting_layout.setContentsMargins(0,0,0,0)
        self.cutting_btn = QPushButton('Cut')
        self.cutting_btn.setStyleSheet('background: #0090ff; color: white; font-weight: bold;')
        self.cutting_btn.clicked.connect(self.handle_cutting)
        self.cutting_status = QLabel('Pending')
        self.cutting_status.setFixedWidth(80)
        self.cutting_status.setStyleSheet('color: orange; background: #222; border-radius: 4px; padding: 2px;')
        cutting_layout.addWidget(self.cutting_btn)
        cutting_layout.addWidget(self.cutting_status)
        manual_layout.addRow('Cutting:', cutting_row)

        # Camera Work After Marking Button and Status
        camera_post_row = QWidget()
        camera_post_layout = QHBoxLayout(camera_post_row)
        camera_post_layout.setContentsMargins(0,0,0,0)
        self.camera_post_btn = QPushButton('Camera Post-Mark')
        self.camera_post_btn.setStyleSheet('background: #0090ff; color: white; font-weight: bold;')
        self.camera_post_btn.clicked.connect(self.handle_camera_post_mark)
        self.camera_post_status = QLabel('Pending')
        self.camera_post_status.setFixedWidth(80)
        self.camera_post_status.setStyleSheet('color: orange; background: #222; border-radius: 4px; padding: 2px;')
        camera_post_layout.addWidget(self.camera_post_btn)
        camera_post_layout.addWidget(self.camera_post_status)
        manual_layout.addRow('Camera Post-Mark:', camera_post_row)

        # Add code comments for clarity
        # All new controls above are for step-by-step manual marking monitoring and control

        # --- End of additional manual marking controls ---

        # (rest of your code remains unchanged)

    def _update_status_circles(self):
        for w, tag_addr, label in self.status_circle_widgets:
            if w is None or sip.isdeleted(w):
                continue
            val = self.tag_manager.get_value(tag_addr)
            if val is None:
                color = '#888'
                status = '?' 
            elif val:
                color = '#0c0'
                status = 'ON'
            else:
                color = '#c00'
                status = 'OFF'
            w.setText(f"{label}: <span style='color:{color};'><b>{status}</b></span>")
            w.setStyleSheet(f"color: #ccc; font-size: 11px;")

    def create_left_panel(self):
        panel = QFrame()
        panel.setFixedWidth(300)
        # panel.setFixedHeight()
        panel.setStyleSheet("background-color: #111; border-radius: 5px;")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # self.timers_panel = TimersPanel()
        # layout.addWidget(self.timers_panel)

        separator = QFrame()
        separator.setFrameShape(QFrame.HLine)
        separator.setFrameShadow(QFrame.Sunken)
        separator.setStyleSheet("background-color: #222;")
        layout.addWidget(separator)

        self.interface_panel = InterfacePanel()
        # layout.addWidget(self.interface_panel)

        # Add InterlocksPanel below interface panel
        self.interlocks_panel = InterlocksPanel()
        # layout.addWidget(self.interlocks_panel)
        # Ensure interlock_mappings is defined
        self.interlock_mappings = {
            'TESA TAPE DETECTION SENSOR': 36,
            'CUTTER COVER SENSOR': 38,
            'HOME POSITION': 20,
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
        }
        
        # ManualControlPanel and coil tag checkboxes are intentionally NOT added to the left panel.
        # They are only present in the right panel for clarity and to avoid duplication.
        
        # Add timer to update interface and interlock panels
        self.interface_update_timer = QTimer(self)
        self.interface_update_timer.timeout.connect(self._update_interface_and_interlocks)
        self.interface_update_timer.start(1000)  # Update every second

        # --- Interlock/Process Status Table --- #
        self.status_table = QTableWidget(0, 2)
        self.status_table.setHorizontalHeaderLabels(["Interlock/Process", "Status"])
        self.status_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(QLabel("<b>Interlock & Process Status</b>"))
        layout.addWidget(self.status_table)
        self.status_items = [
            {"name": "Servo Ready", "tag": "ServoReady"},
            {"name": "Laser Ready", "tag": "LaserReady"},
            {"name": "Camera Ready", "tag": "CameraReady"},
            {"name": "Safety Interlock", "tag": "SafetyInterlock"},
            {"name": "Manual Mode Enabled", "tag": "ManualModeEnabled"},
        ]
        self.status_table.setRowCount(len(self.status_items))
        self.status_update_timer = QTimer(self)
        self.status_update_timer.timeout.connect(self.update_status_table)
        self.status_update_timer.start(1000)
        self.update_status_table()
        layout.addStretch()
        return panel

    def update_status_table(self):
        tag_manager = self.tag_manager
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

    def create_right_panel(self):
        lamp1_addresses = self._get_tower_lamp_addresses(1)
        lamp2_addresses = self._get_tower_lamp_addresses(2)
        self.manual_control_panel = ManualControlPanel()
        # Tower Lamp 1 Test
        lamp1_group = QGroupBox('Tower Lamp 1 Test')
        lamp1_layout = QHBoxLayout()
        lamp1_group.setLayout(lamp1_layout)
        self.tower_lamp1_buttons = {}
        for color in ['Red', 'Amber', 'Green', 'Blue', 'White']:
            addr = lamp1_addresses[color.lower()]
            btn = QPushButton(f'{color}: OFF')
            btn.setCheckable(True)
            style = {
                'Red': 'background: #c00; color: white;',
                'Amber': 'background: #ffb400; color: black;',
                'Green': 'background: #0c0; color: white;',
                'Blue': 'background: #0090ff; color: white;',
                'White': 'background: #fff; color: #222;'
            }[color]
            btn.setStyleSheet(style + ' font-weight: bold;')
            btn.clicked.connect(lambda checked, a=addr, c=color: self._toggle_tower_lamp(a, c, lamp=1))
            lamp1_layout.addWidget(btn)
            self.tower_lamp1_buttons[color] = btn
        self.manual_control_panel.layout().addWidget(lamp1_group)
        # Tower Lamp 2 Test
        lamp2_group = QGroupBox('Tower Lamp 2 Test')
        lamp2_layout = QHBoxLayout()
        lamp2_group.setLayout(lamp2_layout)
        self.tower_lamp2_buttons = {}
        for color in ['Red', 'Amber', 'Green', 'Blue', 'White']:
            addr = lamp2_addresses[color.lower()]
            btn = QPushButton(f'{color}: OFF')
            btn.setCheckable(True)
            style = {
                'Red': 'background: #c00; color: white;',
                'Amber': 'background: #ffb400; color: black;',
                'Green': 'background: #0c0; color: white;',
                'Blue': 'background: #0090ff; color: white;',
                'White': 'background: #fff; color: #222;'
            }[color]
            btn.setStyleSheet(style + ' font-weight: bold;')
            btn.clicked.connect(lambda checked, a=addr, c=color: self._toggle_tower_lamp(a, c, lamp=2))
            lamp2_layout.addWidget(btn)
            self.tower_lamp2_buttons[color] = btn
        self.manual_control_panel.layout().addWidget(lamp2_group)
        # Add output control buttons for LIGHT and AC (example)
        self.output_buttons = {}
        output_group = QGroupBox('Output Controls')
        output_layout = QHBoxLayout()
        output_group.setLayout(output_layout)
        for label, addr, style in [
            ('LIGHT', 122, 'background: #ff0; color: #222;'),
            ('AC', 112, 'background: #0ff; color: #222;')
        ]:
            btn = QPushButton(f'{label}: OFF')
            btn.setCheckable(True)
            btn.setStyleSheet(style + ' font-weight: bold;')
            btn.clicked.connect(lambda checked, a=addr, l=label: self._toggle_output_coil(a, l))
            output_layout.addWidget(btn)
            self.output_buttons[label] = (btn, addr)
        self.manual_control_panel.layout().addWidget(output_group)
        # Timer to update button states
        self.output_btn_timer = QTimer(self)
        self.output_btn_timer.timeout.connect(self._update_output_buttons)
        self.output_btn_timer.start(500)
        # Add Laser Error Reset button
        self.laser_error_reset_btn = QPushButton('Laser Error Reset')
        self.laser_error_reset_btn.setStyleSheet('background-color: orange; color: black; font-weight: bold;')
        self.laser_error_reset_btn.clicked.connect(self._reset_laser_error)
        self.manual_control_panel.layout().addWidget(self.laser_error_reset_btn)
        # Add LVDT status label to right panel
        self.lvdt_status_label = QLabel("LVDT: Unknown")
        self.lvdt_status_label.setStyleSheet("font-size: 14px; font-weight: bold; color: gray;")
        self.manual_control_panel.layout().addWidget(self.lvdt_status_label)
        return self.manual_control_panel

    def _reset_laser_error(self):
        # Attempt to set FAULT RESET coil (if available)
        # Find coil with description 'FAULT RESET' (address 22 if tags.json is correct)
        try:
            self.tag_manager.set_value(124, True)
            self.append_status_log('Laser Error Reset: FAULT RESET coil set to True.')
        except Exception as e:
            self.append_status_log(f'Laser Error Reset failed: {e}')

    def _toggle_tower_lamp(self, address, color, lamp=1):
        print(f"[DEBUG] _toggle_tower_lamp called for {address}, color={color}, lamp={lamp}")
        current = bool(self.tag_manager.get_value(address))
        new_value = not current
        if self.modbus_io:
            print(f"[DEBUG] Calling modbus_io.write_output({address}, {new_value})")
            self.modbus_io.write_output(address, new_value)
        self.tag_manager.set_value(address, new_value)
        self._update_tower_lamp_buttons()

    def _update_tower_lamp_buttons(self):
        # Update Tower Lamp 1
        lamp1_addresses = self._get_tower_lamp_addresses(1)
        for color in ['Red', 'Amber', 'Green', 'Blue', 'White']:
            addr = lamp1_addresses[color.lower()]
            btn = self.tower_lamp1_buttons.get(color)
            if btn and addr is not None:
                state = bool(self.tag_manager.get_value(addr))
                btn.setChecked(state)
                btn.setText(f'{color}: {"ON" if state else "OFF"}')
        # Update Tower Lamp 2
        lamp2_addresses = self._get_tower_lamp_addresses(2)
        for color in ['Red', 'Amber', 'Green', 'Blue', 'White']:
            addr = lamp2_addresses[color.lower()]
            btn = self.tower_lamp2_buttons.get(color)
            if btn and addr is not None:
                state = bool(self.tag_manager.get_value(addr))
                btn.setChecked(state)
                btn.setText(f'{color}: {"ON" if state else "OFF"}')

    def _load_default_indicators(self):
        """Loads the equipment indicators from the predefined layout."""
        # Clear existing indicators
        self._clear_existing_indicators()
        
        # Load from hardcoded layout first
        for equipment in EQUIPMENT_LAYOUT:
            item = StatusIndicatorItem(
                name=equipment['name'],
                tag_address=equipment['tag'],
                tag_manager=self.tag_manager
            )
            item.setPos(QPointF(*equipment['position']))
            self.scene.addItem(item)
            
        # Also add indicators for any tags that have descriptions matching equipment names
        self._add_dynamic_indicators()
        
    def _clear_existing_indicators(self):
        """Clear all existing status indicators from the scene"""
        items_to_remove = []
        for item in self.scene.items():
            if isinstance(item, StatusIndicatorItem):
                items_to_remove.append(item)
        
        for item in items_to_remove:
            self.scene.removeItem(item)
        
        print(f"[DEBUG] Cleared {len(items_to_remove)} existing indicators")
        
    def _add_dynamic_indicators(self):
        """Add indicators for tags that might represent equipment"""
        if not hasattr(self, 'tag_manager') or not self.tag_manager:
            return
            
        # Get all tags from tag manager
        tags = self.tag_manager.list_tags()
        
        # Track used positions to avoid overlaps
        used_positions = set()
        
        for tag in tags:
            should_show = False
            position = None
            tag_desc = tag.get('description', '')
            if tag_desc is None:
                tag_desc = ''
            tag_desc = (tag_desc or '').upper()
            address = tag.get('address')
            # ...rest of your logic...
            
        # Create indicator if we found a match
        if should_show and position:
            # Create a shorter name for display
            display_name = tag_desc[:15] + "..." if len(tag_desc) > 15 else tag_desc
            
            item = StatusIndicatorItem(
                name=display_name,
                tag_address=address,
                tag_manager=self.tag_manager
            )
            item.setPos(QPointF(*position))
            self.scene.addItem(item)
            print(f"[DEBUG] Added indicator for {tag_desc} at position {position}")
                    
    def _find_available_position(self, base_pos, used_positions, spacing=80):
        """Find an available position near the base position"""
        x, y = base_pos
        
        # Get view boundaries to avoid scroll bar overlap
        view_width = self.view.width() if hasattr(self, 'view') else 800
        view_height = self.view.height() if hasattr(self, 'view') else 600
        
        # Reserve space for scroll bars (typically 20px)
        scroll_bar_width = 20
        max_x = view_width - scroll_bar_width - 30  # 30px margin
        max_y = view_height - scroll_bar_width - 30  # 30px margin
        
        for offset in range(0, 1000, spacing):
            for dx in [-offset, 0, offset]:
                for dy in [-offset, 0, offset]:
                    pos = (x + dx, y + dy)
                    # Check if position is within view boundaries and not used
                    if (pos not in used_positions and 
                        0 <= pos[0] <= max_x and 
                        0 <= pos[1] <= max_y):
                        return pos
        return base_pos  # Fallback
        
    def _refresh_indicators(self):
        """Refresh the equipment indicators to reflect current tags"""
        print("[DEBUG] Refreshing equipment indicators...")
        self._load_default_indicators()
        self.append_status_log("Equipment indicators refreshed")
        
    def _check_tag_changes(self):
        """Check if tags have changed and refresh indicators if needed"""
        if not hasattr(self, 'tag_manager') or not self.tag_manager:
            return
            
        current_tag_count = len(self.tag_manager.list_tags())
        if current_tag_count != self.last_tag_count:
            print(f"[DEBUG] Tag count changed from {self.last_tag_count} to {current_tag_count}")
            self.last_tag_count = current_tag_count
            self._refresh_indicators()

    def add_equipment(self, name, position, icon_path, tag=None):
        pixmap = QPixmap(icon_path)
        if pixmap.isNull():
            pixmap = QPixmap(64, 64)
            pixmap.fill(QColor("magenta"))

        item = EquipmentItem(name, pixmap, icon_path, self.tag_manager)
        item.setPos(position)
        if tag:
            item.tag_address = tag
            item.setToolTip(f"Tag: {item.tag_address} - {self.tag_manager.get_tag_info(item.tag_address).get('name', 'N/A')}")

        item.itemDeleted.connect(self.handle_item_deleted)
        self.scene.addItem(item)
        self.elements.append({'name': name, 'item': item, 'tag': item.tag_address, 'icon': icon_path})

    def handle_item_deleted(self, item_to_delete):
        element_to_remove = None
        for element in self.elements:
            if element['item'] is item_to_delete:
                element_to_remove = element
                break
        if element_to_remove:
            self.elements.remove(element_to_remove)

    def _add_new_equipment(self):
        icon_path, _ = QFileDialog.getOpenFileName(self, "Select Equipment Icon", "", "Image Files (*.png *.jpg *.bmp)")
        if not icon_path:
            return
        name, ok = QInputDialog.getText(self, "Equipment Name", "Enter a name for the new equipment:")
        if ok and name:
            self.add_equipment(name, QPointF(100, 100), icon_path)

    def _save_layout(self):
        file_path, _ = QFileDialog.getSaveFileName(self, "Save Layout", "", "JSON Files (*.json)")
        if not file_path:
            return
        layout_data = []
        for element in self.elements:
            item = element['item']
            layout_data.append({
                'name': item.name, 'icon': item.icon_path, 'tag': item.tag_address,
                'pos': {'x': item.pos().x(), 'y': item.pos().y()},
                'size': item.pixmap().width()
            })
        with open(file_path, 'w') as f:
            json.dump(layout_data, f, indent=4)

    def _load_layout(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Load Layout", "", "JSON Files (*.json)")
        if not file_path:
            return
        self.scene.clear()
        self.elements.clear()
        with open(file_path, 'r') as f:
            layout_data = json.load(f)
        for data in layout_data:
            pos = QPointF(data['pos']['x'], data['pos']['y'])
            self.add_equipment(data['name'], pos, data['icon'], data['tag'])
            if 'size' in data and self.elements:
                item = self.elements[-1]['item']
                pixmap = item.pixmap().scaled(data['size'], data['size'], Qt.KeepAspectRatio, Qt.SmoothTransformation)
                item.setPixmap(pixmap)

    def _update_scene(self):
        """Force the scene to update for status indicators"""
        if hasattr(self, 'scene') and self.scene:
            self.scene.update()
            
        # Debug: Print current tag values for equipment
        if hasattr(self, 'tag_manager') and self.tag_manager:
            print(f"[DEBUG] Equipment tag values:")
            for equipment in EQUIPMENT_LAYOUT:
                tag_value = self.tag_manager.get_value(equipment['tag'])
                tag_info = self.tag_manager.get_tag_info(equipment['tag'])
                description = tag_info.get('description', 'N/A') if tag_info else 'N/A'
                print(f"  {equipment['name']} (tag {equipment['tag']}): {tag_value} - {description}")
            
            # Also show some dynamic indicators
            print(f"[DEBUG] Dynamic indicators count: {len([item for item in self.scene.items() if isinstance(item, StatusIndicatorItem)])}")
            
        if hasattr(self, 'tower_lamp1_indicator'):
            self.tower_lamp1_indicator.update_status()
        if hasattr(self, 'tower_lamp2_indicator'):
            self.tower_lamp2_indicator.update_status()
        if hasattr(self, 'laser_status_indicator'):
            self.laser_status_indicator.update_status()



    def _update_status(self):
        # Update Modbus status
        if hasattr(self, 'modbus_poller') and self.modbus_poller:
            try:
                status_str = self.modbus_poller.get_status()
                health = self.modbus_poller.get_polling_health()
                print(f"[DEBUG] _update_status: status_str={status_str}, health={health}")
                
                # Compose a detailed status message for all possible states
                if not hasattr(self.modbus_poller, '_thread') or self.modbus_poller._thread is None or not self.modbus_poller._thread.is_alive():
                    color = 'gray'
                    text = f"Not Started ({status_str})"

                    
                elif health:
                    if health.get('ok'):
                        color = 'green'
                        last_poll = health.get('last_poll_time')
                        if last_poll:
                            if isinstance(last_poll, datetime.datetime):
                                time_str = last_poll.strftime('%H:%M:%S')
                            else:
                                time_str = f"{int(time.time() - last_poll)}s ago"
                        else:
                            time_str = "N/A"
                        text = f"Polling (Connected: {status_str}) | Last poll: {time_str}"
                    elif health.get('last_poll_error'):
                        color = 'red'
                        last_poll = health.get('last_poll_time')
                        if last_poll:
                            if isinstance(last_poll, datetime.datetime):
                                time_str = last_poll.strftime('%H:%M:%S')
                            else:
                                time_str = f"{int(time.time() - last_poll)}s ago"
                        else:
                            time_str = "N/A"
                        text = f"ERROR ({status_str}): {health['last_poll_error']} | Last poll: {time_str}"
                    else:
                        color = 'gray'
                        last_poll = health.get('last_poll_time')
                        if last_poll:
                            if isinstance(last_poll, datetime.datetime):
                                time_str = last_poll.strftime('%H:%M:%S')
                            else:
                                time_str = f"{int(time.time() - last_poll)}s ago"
                        else:
                            time_str = "N/A"
                        text = f"No Response ({status_str}) | Last poll: {time_str}"
                else:
                    color = 'gray'
                    text = f"Unknown Status ({status_str})"
                    
                print(f"Updating Modbus status label: {text}")
                self.modbus_status_label.setText(f'Modbus: {text}')
                self.modbus_status_label.setStyleSheet(f'color: {color}; padding: 4px;')
                
            except Exception as e:
                print(f"[ERROR] Error updating Modbus status: {e}")
                self.modbus_status_label.setText('Modbus: Error')
                self.modbus_status_label.setStyleSheet('color: red; padding: 4px;')
        else:
            # No Modbus poller available
            self.modbus_status_label.setText('Modbus: Not Available plant')
            self.modbus_status_label.setStyleSheet('color: gray; padding: 4px;')
            
        # Update Auto Mode heading and button
        if self.auto_mode and hasattr(self.auto_mode, 'is_running'):
            if self.auto_mode.is_running:
                self.auto_mode_heading.setText("AUTO ON")
                self.auto_mode_heading.setStyleSheet("color: green;")
                self.auto_mode_btn.setText("Stop Auto Mode")
                self.auto_mode_btn.setStyleSheet("background-color: red; color: white; padding: 8px;")
            else:
                self.auto_mode_heading.setText("AUTO OFF")
                self.auto_mode_heading.setStyleSheet("color: red;")
                self.auto_mode_btn.setText("Start Auto Mode")
                self.auto_mode_btn.setStyleSheet("background-color: green; color: white; padding: 8px;")

    def toggle_auto_mode(self):
        # Directly set the Auto Mode output tag, matching Tkinter logic
        auto_mode_tag = None
        try:
            if hasattr(self.tag_manager, 'list_tags'):
                for tag in self.tag_manager.list_tags():
                    if tag.get('direction') == 'output' and 'auto' in tag.get('description', '').lower():
                        auto_mode_tag = tag['address']
                        break
            QMessageBox.warning(self, 'EMERGENCY STOP', f'BE {auto_mode_tag }EMERGENCY STOP activated!')
            if auto_mode_tag:
                self.tag_manager.set_value(auto_mode_tag, True)
                self._toggle_output_coil(66, 'AC')
        except Exception as e:
            print(f"Error setting auto mode tag: {e}")
        # Also call the controller logic
        if self.auto_mode and hasattr(self.auto_mode, 'is_running'):
            if self.auto_mode.is_running:
                self.auto_mode.stop()
            else:
                self.auto_mode.start()



    def update_modbus_status(self, status_str, color):
        """
        Slot: Update the Modbus status label and color from the main application or poller signal.
        """
        self.modbus_status_label.setText(f'Modbus: {status_str}')
        self.modbus_status_label.setStyleSheet(f'color: {color}; padding: 4px;')

    def _update_system_health(self):
        """Update system health panel with tag manager values"""
        if not hasattr(self, 'tag_manager') or not self.tag_manager:
            return
            
        try:
            # --- Power-Up Sequence ---
            # surge_addr = self.get_address_by_description('SURGE ARRESTER FEEDBACK', 0)
            # modular_io_addr = self.get_address_by_description('TO MODULAR IO POWER 24VDC', 10)
            # surge_ok = self.tag_manager.get_value(surge_addr)
            # modular_io_ok = self.tag_manager.get_value(modular_io_addr)
            # if surge_ok and modular_io_ok:
            #     self.health_panel.update_status('power_up', 'OK')
            # else:
            #     self.health_panel.update_status('power_up', 'FAILED')

            control_on_addr = self.get_address_by_description('CONTROL ON F/B', 31)
            control_on = self.tag_manager.get_value(control_on_addr)
            control_power_on_addr = self.tag_manager.get_address_by_description('CONTROL POWER ON', 64)
            control_power_on_val= bool(self.tag_manager.get_value(control_power_on_addr))
           
            if control_on:
                self.health_panel.update_status('power_up', 'OK')
                try:
                         if not control_power_on_val or control_power_on_val == False :
                               self.modbus_io.write_output(control_power_on_addr, True)
                               self.tag_manager.set_value(control_power_on_addr, True)

                except Exception:
                    pass                    
            else:
                if control_power_on_val or control_power_on_val == True:
                         self.modbus_io.write_output(control_power_on_addr, False)
                         self.tag_manager.set_value(control_power_on_addr, False)
                self.health_panel.update_status('power_up', 'FAILED')
                               
            # --- AC Health ---
            ac_feedback_addr = self.get_address_by_description('CONTROLLER AC FEEDBACK', 1)
            ac_feedback = self.tag_manager.get_value(ac_feedback_addr)
            if ac_feedback:
                self.health_panel.update_status('ac_health', 'OK')
            else:
                self.health_panel.update_status('ac_health', 'FAULT')
                
            # --- Laser Health ---
            laser_feedback_addr = self.get_address_by_description('LASER TRIGGER READY', 68)
            laser_feedback = self.tag_manager.get_value(laser_feedback_addr)
            if laser_feedback:
                self.health_panel.update_status('laser_health', 'OK')
            else:
                self.health_panel.update_status('laser_health', 'FAULT')
                
            # --- Fume Extractor ---
            fume_ready_addr = self.get_address_by_description('FUME EXTRACTOR READY', 46)
            fume_ready = self.tag_manager.get_value(fume_ready_addr)
            if fume_ready:
                self.health_panel.update_status('fume_health', 'OK')
            else:
                self.health_panel.update_status('fume_health', 'NOT READY')
                
            # --- Servo Health ---
            home_pos_addr = self.get_address_by_description('HOME POSITION', 18)
            home_pos = self.tag_manager.get_value(home_pos_addr)
            if home_pos:
                self.health_panel.update_status('servo_health', 'OK')
            else:
                self.health_panel.update_status('servo_health', 'NOT HOME')
                
            # --- Emergency ---
            emg1_addr = self.get_address_by_description('PANEL EMG STOP', 27)
            emg2_addr = self.get_address_by_description('OPERATOR PANEL EMG STOP FEEDBACK', 32)
            emg1 = self.tag_manager.get_value(emg1_addr)
            emg2 = self.tag_manager.get_value(emg2_addr)
            if not emg1 or not emg2:
                self.health_panel.update_status('emergency', 'EMERGENCY!')
            else:
                self.health_panel.update_status('emergency', 'Normal')
                
            # --- Fire Alarm ---
            fire_addr = self.get_address_by_description('SMOKE DETECTOR ALARM', 33)
            fire = self.tag_manager.get_value(fire_addr)
            if fire:
                self.health_panel.update_status('fire_alarm', 'FIRE!')
            else:
                self.health_panel.update_status('fire_alarm', 'Normal')
                
            # --- Lockout ---
            # Example: lockout if power-up failed or emergency
            power_up_status = self.health_panel.status_labels.get('power_up', None)
            emergency_status = self.health_panel.status_labels.get('emergency', None)
            if (power_up_status and power_up_status.value_label.text() == 'FAILED') or \
               (emergency_status and emergency_status.value_label.text() == 'EMERGENCY!'):
                self.health_panel.update_status('lockout', 'LOCKED')
            else:
                self.health_panel.update_status('lockout', 'Unlocked')
                
        except Exception as e:
            print(f"[ERROR] Error updating system health: {e}")

    def _update_interface_and_interlocks(self):
        print("[DEBUG] _update_interface_and_interlocks called")
        # Update interface panel statuses
        if hasattr(self, 'interface_panel'):
            laser_ready_addr = self.get_address_by_description('LASER TRIGGER READY', 68)
            laser_ready = self.tag_manager.get_value(laser_ready_addr)
            self.interface_panel.set_status('laser_ready', laser_ready)

            laser_error_addr = self.get_address_by_description('LASER CONTROLLER ERROR', 41)
            laser_error = self.tag_manager.get_value(laser_error_addr)
            self.interface_panel.set_status('laser_error', not laser_error)  # Invert for status

            camera_ready_addr = self.get_address_by_description('CAMERA RUN', 36)
            camera_ready = self.tag_manager.get_value(camera_ready_addr)
            self.interface_panel.set_status('camera_ready', camera_ready)

            camera_error_addr = self.get_address_by_description('CAMERA ERROR', 35)
            camera_error = self.tag_manager.get_value(camera_error_addr)
            self.interface_panel.set_status('camera_error', not camera_error)  # Invert for status

            servo_ready_addr = self.get_address_by_description('HOME POSITION', 18)
            servo_ready = self.tag_manager.get_value(servo_ready_addr)
            self.interface_panel.set_status('servo_ready', servo_ready)

        if not hasattr(self, 'interlock_mappings') or not hasattr(self, 'interlocks_panel'):
            print("[DEBUG] Missing interlock_mappings or interlocks_panel")
            return
        for desc, address in self.interlock_mappings.items():
            value = self._get_interlock_value(address)
            self.interlocks_panel.set_status(desc, value)



    def SUCTION_CYCLE_1_ON_FUNCTION(self):
        health = self.modbus_poller.get_polling_health()
        if health:
            self.modbus_health = health.get('ok')
            if not health.get('ok'):
                return
        manual_mode_addr = self.get_address_by_description('MANUAL', 18)  # Manual mode input
        auto_mode_addr = self.get_address_by_description('AUTO', 19)   # Auto mode input
        manual_mode_on = bool(self.tag_manager.get_value(manual_mode_addr))
        auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))
        enabled = manual_mode_on and not auto_mode_on

        #Suction
        suction_1_output_addr1 = self.get_address_by_description('ID LABEL VACCUM SLV',133)
        # suction_2_output_addr = self.get_address_by_description('STACKER VACCUM SLV',134)
        
        suction_1_input_address1 = self.get_address_by_description('SUCTION CYL 1 ON',35)
        suction_1_input_value1 = bool(self.tag_manager.get_value(suction_1_input_address1)) if suction_1_input_address1 is not None else False

        # suction_2_input_address = self.get_address_by_description('SUCTION CYL 2 ON',36)
        # suction_2_input_value = bool(self.tag_manager.get_value(suction_2_input_address)) if suction_2_input_address is not None else False

        #Popup
        # stacker_pop_up_output_addr = self.get_address_by_description('STACKER POP UP OUT',130) 
        # stacker_pop_down_output_addr = self.get_address_by_description('STACKER POP DWN OUT',131)     

        # stacker_popup_input_up_address = self.get_address_by_description('ID LABEL STACKER STACKER UP',39)  
        # stacker_popup_input_down_address = self.get_address_by_description('ID LABEL STACKER STACKER DOWN',40)  

        # stacker_popup_input_up_value = bool(self.tag_manager.get_value(stacker_popup_input_up_address)) if stacker_popup_input_up_address is not None else False           

        # stacker_popup_input_down_value = bool(self.tag_manager.get_value(stacker_popup_input_down_address)) if stacker_popup_input_down_address is not None else False           

        id_label_popup_input_addressUP1 = self.get_address_by_description('POPUP UP',42)
        id_label_popup_input_addressDWN1 = self.get_address_by_description('POPUP DOWN',41)

        id_label_holder_ouput_UP_addr1 = self.get_address_by_description('ID LABEL HOLDER UP',138)
        id_label_holder_ouput_DOWN_addr1 = self.get_address_by_description('ID LABEL HOLDER DOWN',139)
        id_label_popup_input_valueUP1 = bool(self.tag_manager.get_value(id_label_popup_input_addressUP1)) if id_label_popup_input_addressUP1 is not None else False           
        id_label_popup_input_valueDWN1 = bool(self.tag_manager.get_value(id_label_popup_input_addressDWN1)) if id_label_popup_input_addressDWN1 is not None else False           
        
        if enabled:
            if suction_1_input_value1:
                 self.modbus_io.write_output(suction_1_output_addr1, True)
                 self.tag_manager.set_value(suction_1_output_addr1, True)  
            else:
                 self.modbus_io.write_output(suction_1_output_addr1, False)
                 self.tag_manager.set_value(suction_1_output_addr1, False)



            # if  suction_2_input_value :                            
            #      self.modbus_io.write_output(suction_2_output_addr, True)
            #      self.tag_manager.set_value(suction_2_output_addr, True)  
            # else:
            #      self.modbus_io.write_output(suction_2_output_addr, False)
            #      self.tag_manager.set_value(suction_2_output_addr, False)  


            # if stacker_popup_input_down_value:
            #      self.modbus_io.write_output(stacker_pop_down_output_addr, True)
            #      self.tag_manager.set_value(stacker_pop_down_output_addr, True)
            #      self.modbus_io.write_output(stacker_pop_up_output_addr, False)
            #      self.tag_manager.set_value(stacker_pop_up_output_addr, False)



            # if stacker_popup_input_up_value:
            #      self.modbus_io.write_output(stacker_pop_up_output_addr, True)
            #      self.tag_manager.set_value(stacker_pop_up_output_addr, True)
            #      self.modbus_io.write_output(stacker_pop_down_output_addr, False)
            #      self.tag_manager.set_value(stacker_pop_down_output_addr, False)



            if id_label_popup_input_valueUP1:
                 self.modbus_io.write_output(id_label_holder_ouput_UP_addr1, True)
                 self.tag_manager.set_value(id_label_holder_ouput_UP_addr1, True)
                 self.modbus_io.write_output(id_label_holder_ouput_DOWN_addr1, False)
                 self.tag_manager.set_value(id_label_holder_ouput_DOWN_addr1, False)

            elif id_label_popup_input_valueDWN1:
                 self.modbus_io.write_output(id_label_holder_ouput_DOWN_addr1, True)
                 self.tag_manager.set_value(id_label_holder_ouput_DOWN_addr1, True)                
                 self.modbus_io.write_output(id_label_holder_ouput_UP_addr1, False)
                 self.tag_manager.set_value(id_label_holder_ouput_UP_addr1, False)










    def _update_manual_mode_status(self):
        health = self.modbus_poller.get_polling_health()
        if health:
            self.modbus_health = health.get('ok')
            if not health.get('ok'):
                return
        if not hasattr(self, '_last_lamponstatus'):
            self._last_lamponstatus = False
        if not hasattr(self, '_lamponstatus'):
            self._lamponstatus = False
        if not hasattr(self, '_off_condition'):
            self._off_condition = None
        if not hasattr(self, '_lamponstatus_off_timer'):
            self._lamponstatus_off_timer = None                
        # --- LAMPONSTATUS LOGIC START ---
        manual_mode_addr = self.get_address_by_description('MANUAL', 18)  # Manual mode input
        auto_mode_addr = self.get_address_by_description('AUTO', 19)   # Auto mode input
        manual_mode_on = bool(self.tag_manager.get_value(manual_mode_addr))
        auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))
        enabled = manual_mode_on and not auto_mode_on
        lamponstatus_addr = self.get_address_by_description('LAMP TEST',25)
        lamponstatus = bool(self.tag_manager.get_value(lamponstatus_addr)) if lamponstatus_addr is not None else False


        lamponstatus_addr1 = self.get_address_by_description('PRINTING NOT OK',105)
        lamponstatus1 = bool(self.tag_manager.get_value(lamponstatus_addr1)) if lamponstatus_addr1 is not None else False


        lamponstatus_addr2 = self.get_address_by_description('OCR SCAN NOT OK',106)
        lamponstatus2 = bool(self.tag_manager.get_value(lamponstatus_addr2)) if lamponstatus_addr2 is not None else False

        lamponstatus_addr3 = self.get_address_by_description('PRINTING OK',101)
        lamponstatus3 = bool(self.tag_manager.get_value(lamponstatus_addr3)) if lamponstatus_addr3 is not None else False

        lamponstatus_addr4 = self.get_address_by_description('HOME POSITION OUT',100)
        lamponstatus4 = bool(self.tag_manager.get_value(lamponstatus_addr4)) if lamponstatus_addr4 is not None else False

        lamponstatus_addr5 = self.get_address_by_description('LAMP TEST OUT',99)
        lamponstatus5 = bool(self.tag_manager.get_value(lamponstatus_addr5)) if lamponstatus_addr5 is not None else False

        # lamponstatus_addr6 = self.get_address_by_description('SERVO REVgggg',68)
        # lamponstatus6 = bool(self.tag_manager.get_value(lamponstatus_addr6)) if lamponstatus_addr6 is not None else False


        # lamponstatus_addr7 = self.get_address_by_description('SERVO REVgggg',67)
        # lamponstatus7 = bool(self.tag_manager.get_value(lamponstatus_addr7)) if lamponstatus_addr7 is not None else False

        def get_all_required_coil_addresses_only_on_condition():
            coil_descs = [
                # All tower lamp coils (by device/type)
                'TOWER LAMP',
                # Explicitly listed coils

                'OCR SCAN NOT OK',
                'PRINTING NOT OK',
                'HOME POSITION NOT OK',
                'ID LABEL AT PICK AREA',
                'OCR SCAN OK',
                'PRINTING OK',
                'LAMP TEST OUT',
                'SERVO REV',
                'SERVO FWD',
                'HOME POSITION NOT OK',
                'OCR SCAN NOT OK'

            ]
            addresses = set()
            tags = self.tag_manager.list_tags()
            for tag in tags:
                if tag.get('type') == 'coil':
                    desc = (tag.get('description') or '').upper()
                    dev = (tag.get('device') or '').upper()
                    # Tower lamp: match device or description
                    if 'TOWER LAMP' in desc or 'TOWER LAMP' in dev:
                        addresses.add(int(tag['address']))
                    # Explicit matches
                    for coil_desc in coil_descs[1:]:
                        if coil_desc in desc:
                            addresses.add(int(tag['address']))
            return list(addresses)




        if auto_mode_on:
             if not self._lamponstatus and  lamponstatus2 and  lamponstatus3 and  lamponstatus4 and lamponstatus5 and lamponstatus7 and lamponstatus6 :
                  # Only turn on coils if they're not already on (prevent continuous writes)
                # if not lamponstatus:
                coil_addresses = get_all_required_coil_addresses_only_on_condition()
                for addr in coil_addresses:
                    current_value = self.tag_manager.get_value(addr)
                    # if  current_value:  # Only write if currently OFF
                    if self.modbus_io:
                        self.modbus_io.write_output(addr, False)
                    self.tag_manager.set_value(addr, False)  
                self.modbus_io.write_output(76, False)
                self.tag_manager.set_value(76, False)  


        # Helper to get all required coil addresses
        if lamponstatus:
           self._lamponstatus =  lamponstatus
        def get_all_required_coil_addresses():
            coil_descs = [
                # All tower lamp coils (by device/type)
                # 'TOWER LAMP',
                # Explicitly listed coils
                'PANEL EMERGENCY STOP',
                'BE EMERGENCY STOP',
                'OCR SCAN NOT OK',
                'PRINTING NOT OK',
                'HOME POSITION NOT OK',
                # 'ID LABEL AT PICK AREA',
                'OCR SCAN OK',
                'PRINTING OK',
                'HOME POSITION',
                'LAMP TEST OUT',
                'SERVO REV',
                'SERVO FWD',
                'AUTO START',
                'HOME POSITION OUT',
                'CONTROL POWER ON'
            ]
            addresses = set()
            tags = self.tag_manager.list_tags()
            for tag in tags:
                if tag.get('type') == 'coil':
                    desc = (tag.get('description') or '').upper()
                    dev = (tag.get('device') or '').upper()
                    # Tower lamp: match device or description
                    # if 'TOWER LAMP' in desc or 'TOWER LAMP' in dev:
                    #     addresses.add(int(tag['address']))
                    # Explicit matches
                    for coil_desc in coil_descs[1:]:
                        if coil_desc in desc:
                            addresses.add(int(tag['address']))
            return list(addresses)



        # If lamponstatus is ON, set all required coils ON and cancel any pending timer
        
#    ////////////////////////// lmap test logic start  ///////////////////

        if manual_mode_on  and not auto_mode_on:
   

            # pass
            if self._lamponstatus:
                # Only turn on coils if they're not already on (prevent continuous writes)
                coil_addresses = get_all_required_coil_addresses()
                for addr in coil_addresses:
                    current_value = self.tag_manager.get_value(addr)
                    if not current_value:  # Only write if currently OFF
                        if self.modbus_io:
                            self.modbus_io.write_output(addr, True)
                        self.tag_manager.set_value(addr, True)
               

            # If lamponstatus transitions from ON to OFF, start a 2s timer to turn off all coils
            elif self._last_lamponstatus and not self._lamponstatus:
                from PyQt5.QtCore import QTimer
                def turn_off_lamps():
                    # Only turn off coils if they're currently on (prevent continuous writes)
                    coil_addresses = get_all_required_coil_addresses()
                    for addr in coil_addresses:
                        current_value = self.tag_manager.get_value(addr)
                        if current_value:  # Only write if currently ON
                            if self.modbus_io:
                                self.modbus_io.write_output(addr, False)
                            self.tag_manager.set_value(addr, False)
                    self._lamponstatus_off_timer = None
                    self._last_lamponstatus = self._lamponstatus

                if self._lamponstatus_off_timer is None:
                    self._lamponstatus_off_timer = QTimer(self)
                    self._lamponstatus_off_timer.setSingleShot(True)
                    self._lamponstatus_off_timer.timeout.connect(turn_off_lamps)
                    self._lamponstatus_off_timer.start(1000)  # Changed from 1ms to 2000ms (2 seconds)
            self._last_lamponstatus = self._lamponstatus
            self._lamponstatus = False



        #    ////////////////////////// lmap test logic end ///////////////////
           
            # if not lamponstatus and 
            # for lamp_num in range(1, self.tower_lamps2.lamp_count + 1):
            # state = operation_config.get(str(lamp_num), "OFF")
            
            # Only update if state has changed
            # if self.tower_lamps2.last_lamp_states.get(lamp_num) != state:
            #     self.tower_lamps2.set_lamp_state(lamp_num, state)
                # self.tower_lamps2.last_lamp_states[lamp_num] = "ON"


                # if self.tower_lamps2._lamponstatus_off_timer is not None:
                #     self.tower_lamps2._lamponstatus_off_timer.stop()
                #     self.tower_lamps2._lamponstatus_off_timer = None
                #     self.tower_lamps2._off_condition = 1
        
        # --- LAMPONSTATUS LOGIC END ---
        # Poll manual mode tag and auto mode input
        # manual_mode_addr = self.get_address_by_description('MANUAL 17')  # Manual mode input
        # auto_mode_addr = self.get_address_by_description('AUTO', 16)   # Auto mode input
        # manual_mode_on = bool(self.tag_manager.get_value(manual_mode_addr))
        # auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))
        # enabled = manual_mode_on and not auto_mode_on
        # Update status label
        if manual_mode_on:
            self.manual_mode_status_label.setText('Manual Mode: ON')
            self.manual_mode_status_label.setStyleSheet('color: green; padding: 4px;')
        else:
            self.manual_mode_status_label.setText('Manual Mode: OFF')
            self.manual_mode_status_label.setStyleSheet('color: gray; padding: 4px;')
        if auto_mode_on  :
            self.auto_mode_heading.setText('AUTO Mode: ON')
            self.auto_mode_heading.setStyleSheet('color: green; padding: 4px;')
        else:
            self.auto_mode_heading.setText('AUTO Mode: OFF')
            self.auto_mode_heading.setStyleSheet('color: gray; padding: 4px;')
        
        # Enable/disable manual control buttons
        for btn in self.manual_control_panel.buttons.values():
            btn.setEnabled(enabled)
        # Also enable/disable tower lamp test buttons
        for btn in getattr(self, 'tower_lamp1_buttons', {}).values():
            btn.setEnabled(enabled)
        for btn in getattr(self, 'tower_lamp2_buttons', {}).values():
            btn.setEnabled(enabled)


        try:
            # Get servo status from servo monitor tab if available
            if hasattr(self, 'servo_monitor_tab') and self.servo_monitor_tab:
                servo_status = self.servo_monitor_tab.get_servo_status()
                if servo_status:
                    servo_connected = servo_status.get('connected', False)
                    servo_on = servo_status.get('servo_on', False)
                    servo_ready = servo_status.get('state', 0) == 1
                    
                    if servo_connected :
                            self.srvo_con_status_label.setText(" Servo : Connected")
                            self.srvo_con_status_label.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
                    else:
                            self.srvo_con_status_label.setText(" Servo  : Disconnected")
                            self.srvo_con_status_label.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
     
                    if servo_on :
                            self.servo_on__status_label.setText(" Servo : ON")
                            self.servo_on__status_label.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
                    else:
                            self.servo_on__status_label.setText(" Servo : OFF")
                            self.servo_on__status_label.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
                
                    if servo_ready:
                            self.servo_state_status_label.setText(f"Servo State : Ready")
                            self.servo_state_status_label.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
                    else:
                            self.servo_state_status_label.setText(f"Servo State : {servo_status.get('state', 0)}")
                            self.servo_state_status_label.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
        except Exception as e:
            # QMessageBox.warning(self, "Servo Status", f'BE {e }EMERGENCY STOP activated!') 
            print(self, "Servo Status error", f'servo error in plant layout ')  

    def manual_mode_guarded(self, fn):
        """Guard for general manual actions (no LVDT check)"""
        def wrapper(*args, **kwargs):
            manual_mode_addr = self.get_address_by_description('MANUAL', 16)  # Manual mode input
            auto_mode_addr = self.get_address_by_description('AUTO', 17)   # Auto mode input
            manual_mode_on = bool(self.tag_manager.get_value(manual_mode_addr))
            auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))
            if manual_mode_on and not auto_mode_on:
                return fn(*args, **kwargs)
            else:
                print("[INFO] Manual action blocked: not in manual mode or auto mode is active.")
        return wrapper

    def laser_marking_guarded(self, fn):
        """Guard for laser marking/trigger actions (LVDT check)"""
        def wrapper(*args, **kwargs):
            manual_mode_addr = self.get_address_by_description('MANUAL', 16)
            auto_mode_addr = self.get_address_by_description('AUTO', 17)
            manual_mode_on = bool(self.tag_manager.get_value(manual_mode_addr))
            auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))
            main_win = self.window()
            lvdt_ok = getattr(main_win, 'lvdt_ok', True)
            if not lvdt_ok:
                QMessageBox.warning(self, "LVDT Interlock", "Laser marking is blocked: LVDT sensor value is out of range.")
                return
            if manual_mode_on and not auto_mode_on:
                return fn(*args, **kwargs)
            else:
                print("[INFO] Manual action blocked: not in manual mode or auto mode is active.")
        return wrapper

    def servo_guarded(self, fn):
        """Guard for servo actions with comprehensive device validation"""
        def wrapper(*args, **kwargs):
            # 1. Basic mode check (existing)
            manual_mode_addr = self.get_address_by_description('MANUAL', 16)
            auto_mode_addr = self.get_address_by_description('AUTO', 17)
            manual_mode_on = bool(self.tag_manager.get_value(manual_mode_addr))
            auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))
            
            if not (not manual_mode_on and auto_mode_on):
                print("[INFO] Manual action blocked: not in manual mode or auto mode is active.")
                return
            
            # 2. Comprehensive device connection validation (like _check_servo_tags)
            servo_connected = False
            servo_on = False
            servo_ready = False
            
            # Get servo status from servo monitor tab if available
            if hasattr(self, 'servo_monitor_tab') and self.servo_monitor_tab:
                servo_status = self.servo_monitor_tab.get_servo_status()
                if servo_status:
                    servo_connected = servo_status.get('connected', False)
                    servo_on = servo_status.get('servo_on', False)
                    servo_ready = servo_status.get('state', 0) == 1
            
            # 3. Handle connection issues with user feedback
            if not servo_connected:
                current_time = time.time()
                if current_time - getattr(self, '_last_servo_connection_popup_time', 0) > self._servo_popup_cooldown:
                    self._show_servo_popup("Servo Not Connected", 
                                         "Servo device is not connected. Please check connection and try again.", 
                                         "error")
                    self._last_servo_connection_popup_time = current_time
                return
            
            # 4. Handle servo not ON
            if servo_connected and not servo_on:
                current_time = time.time()
                if current_time - getattr(self, '_last_servo_connection_popup_time', 0) > self._servo_popup_cooldown:
                    self._show_servo_popup("Servo Not ON", 
                                         "Servo is connected but not turned ON. Please turn servo ON first.", 
                                         "warning")
                    self._last_servo_connection_popup_time = current_time
                return
            
            # 5. Handle servo not ready
            if servo_on and not servo_ready:
                current_time = time.time()
                if current_time - getattr(self, '_last_servo_connection_popup_time', 0) > self._servo_popup_cooldown:
                    self._show_servo_popup("Servo Not Ready", 
                                         "Servo is ON but not ready. Check for errors or wait for servo to initialize.", 
                                         "warning")
                    self._last_servo_connection_popup_time = current_time
                return
            
            # 6. Execute if all checks pass
            return fn(*args, **kwargs)
        return wrapper

    def laser_guarded(self, fn):
        """Guard for laser actions with device validation"""
        def wrapper(*args, **kwargs):
            # 1. Basic mode check (existing)
            manual_mode_addr = self.get_address_by_description('MANUAL', 16)
            auto_mode_addr = self.get_address_by_description('AUTO', 17)
            manual_mode_on = bool(self.tag_manager.get_value(manual_mode_addr))
            auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))
            
            if not (manual_mode_on and not auto_mode_on):
                print("[INFO] Manual action blocked: not in manual mode or auto mode is active.")
                return
            
            # 2. Laser device validation
            if not hasattr(self, 'laser_control') or not self.laser_control:
                current_time = time.time()
                if current_time - getattr(self, '_last_laser_connection_popup_time', 0) > getattr(self, '_servo_popup_cooldown', 10):
                    self._show_servo_popup("Laser Not Available", 
                                         "Laser control is not available. Please check laser connection.", 
                                         "error")
                    self._last_laser_connection_popup_time = current_time
                return
            
            # 3. Check laser ready status
            try:
                success, ready_resp = self.laser_control._send_raw(b'RX,Ready\r')
                laser_ready = b'READY' in ready_resp.upper() if success else False
                
                if not laser_ready:
                    current_time = time.time()
                    if current_time - getattr(self, '_last_laser_connection_popup_time', 0) > getattr(self, '_servo_popup_cooldown', 10):
                        self._show_servo_popup("Laser Not Ready", 
                                             f"Laser is not ready. Response: {ready_resp}", 
                                             "warning")
                        self._last_laser_connection_popup_time = current_time
                    return
            except Exception as e:
                current_time = time.time()
                if current_time - getattr(self, '_last_laser_connection_popup_time', 0) > getattr(self, '_servo_popup_cooldown', 10):
                    self._show_servo_popup("Laser Communication Error", 
                                         f"Error communicating with laser: {str(e)}", 
                                         "error")
                    self._last_laser_connection_popup_time = current_time
                return
            
            # 4. Execute if all checks pass
            return fn(*args, **kwargs)
        return wrapper

    def _connect_manual_controls(self):
        button_handlers = {
            # Servo actions use enhanced servo guard with device validation
            # "SERVO ON": self.servo_guarded(self.handle_servo_on),
            # "SERVO OFF": self.servo_guarded(self.handle_servo_off),
            # "SERVO RESET": self.servo_guarded(self.handle_servo_reset),
            "SERVO HOME": self.servo_guarded(self.handle_servo_home),
            # "SERVO FWD": self.servo_guarded(self.handle_servo_fwd),
            # "SERVO REV": self.servo_guarded(self.handle_servo_rev),
            # Laser actions use enhanced laser guard with device validation
            # "LASER ON": self.laser_guarded(self.handle_laser_on),
            # "LASER OFF": self.laser_guarded(self.handle_laser_off),
            # # Other outputs (lights, AC, etc.) use general guard
            # "GUIDE ON": self.manual_mode_guarded(self.handle_guide_on),
            # "GUIDE OFF": self.manual_mode_guarded(self.handle_guide_off),
            "LIGHT ON": self.manual_mode_guarded(self.handle_light_on),
            "LIGHT OFF": self.manual_mode_guarded(self.handle_light_off),
            "AC ON ": self.manual_mode_guarded(self.handle_ac_on),
            "AC OFF ": self.manual_mode_guarded(self.handle_ac_off),
            "CUTTER UP": self.manual_mode_guarded(self.handle_cutter_up),
            "CUTTER DOWN": self.manual_mode_guarded(self.handle_cutter_down),
            # "TAPE CUT": self.manual_mode_guarded(self.handle_tape_cut),
            "FUME ON": self.manual_mode_guarded(self.handle_fume_on),
            "FUME OFF": self.manual_mode_guarded(self.handle_fume_off),
            # "IONIZER ON": self.manual_mode_guarded(self.handle_ionizer_on),
            # "IONIZER OFF": self.manual_mode_guarded(self.handle_ionizer_off),
            # Advanced pulse position control
            # "ADVANCE PULSE": self.manual_mode_guarded(self.handle_advance_pulse_position),
            # Add more as needed
        }
        for btn_text, handler in button_handlers.items():
            btn = self.manual_control_panel.buttons.get(btn_text)
            if btn:
                btn.clicked.connect(handler)

    # --- Manual control handlers (stubs) ---
    def handle_servo_on(self, *args, **kwargs):
        print("[DEBUG] handle_servo_on called")
        """Turn the servo ON in manual mode."""
        if hasattr(self.manual_control_panel, 'servo_control_mode_checkbox') and self.manual_control_panel.servo_control_mode_checkbox.isChecked():
            servo_on_addr = self.get_address_by_description('SERVO ON', 3)
            print(f"[DEBUG] Manual Write: SERVO ON (coil tag) -> address {servo_on_addr}, value True")
            result = self.modbus_io.write_output(servo_on_addr, True) if self.modbus_io else None
            print(f"[DEBUG] Write result: {result}")
            self.tag_manager.set_value(servo_on_addr, True)
            readback = self.tag_manager.get_value(servo_on_addr)
            color = 'green' if readback else 'red'
            self.button_color_changed.emit('SERVO ON', color)
            print(f"[DEBUG] Readback after write: address {servo_on_addr}, value {readback}")
            self.append_status_log("Manual: SERVO ON (coil tag) command sent.")
        elif self.servo_control:
            self.servo_control.servo_on()
            self.append_status_log("Manual: SERVO ON command sent.")
        else:
            self.append_status_log("Manual: SERVO ON failed (no servo_control instance).")
    def handle_servo_off(self, *args, **kwargs):
        print("[DEBUG] handle_servo_off called")
        """Turn the servo OFF in manual mode."""
        if hasattr(self.manual_control_panel, 'servo_control_mode_checkbox') and self.manual_control_panel.servo_control_mode_checkbox.isChecked():
            servo_off_addr = self.get_address_by_description('SERVO OFF', 4)
            print(f"[DEBUG] Manual Write: SERVO OFF (coil tag) -> address {servo_off_addr}, value True")
            result = self.modbus_io.write_output(servo_off_addr, True) if self.modbus_io else None
            print(f"[DEBUG] Write result: {result}")
            self.tag_manager.set_value(servo_off_addr, True)
            readback = self.tag_manager.get_value(servo_off_addr)
            print(f"[DEBUG] Readback after write: address {servo_off_addr}, value {readback}")
            self.append_status_log("Manual: SERVO OFF (coil tag) command sent.")
        elif self.servo_control:
            self.servo_control.servo_off()
            self.append_status_log("Manual: SERVO OFF command sent.")
        else:
            self.append_status_log("Manual: SERVO OFF failed (no servo_control instance).")
    def handle_servo_reset(self, *args, **kwargs):
        print("[DEBUG] handle_servo_reset called")
        """Reset the servo in manual mode."""
        if self.servo_control:
            self.servo_control.set_motion_params(0, 0, 0)  # Example reset logic
            self.append_status_log("Manual: SERVO RESET command sent.")
        else:
            self.append_status_log("Manual: SERVO RESET failed (no servo_control instance).")
    # def handle_servo_home(self, *args, **kwargs):
    #     print("[DEBUG] handle_servo_home called")
    #     """Home the servo in manual mode."""
    #     if self.servo_control:
    #         self.servo_control.home()
    #         self.append_status_log("Manual: SERVO HOME command sent.")
    #     else:
    #         self.append_status_log("Manual: SERVO HOME failed (no servo_control instance).")
    
    def set_manual_btn_color(self, btn_name, color):
        btn = self.manual_control_panel.buttons.get(btn_name)
        if btn:
            if color == 'green':
                btn.setStyleSheet('background-color: green; color: white; font-weight: bold;')
            elif color == 'red':
                btn.setStyleSheet('background-color: red; color: white; font-weight: bold;')
            elif color == 'default':
                # Reset to default button style
                btn.setStyleSheet('')
            else:
                btn.setStyleSheet('')
    
    
    
    def handle_laser_on(self, *args, **kwargs):
        print("[DEBUG] handle_laser_on called")
        """Turn the laser ON in manual mode."""
        try:
            if hasattr(self.manual_control_panel, 'laser_control_mode_checkbox') and self.manual_control_panel.laser_control_mode_checkbox.isChecked():
                laser_on_addr = self.get_address_by_description('LASER ON', 41)
                print(f"[DEBUG] Laser ON (coil tag) -> address {laser_on_addr}, value True")
                result = self.modbus_io.write_output(laser_on_addr, True) if self.modbus_io else None
                print(f"[DEBUG] Write result: {result}")
                self.tag_manager.set_value(laser_on_addr, True)
                readback = self.tag_manager.get_value(laser_on_addr)
                print(f"[DEBUG] Readback after write: address {laser_on_addr}, value {readback}")
                color = 'green' if readback else 'red'
                self.button_color_changed.emit('LASER ON', color)
                self.append_status_log("Manual: LASER ON (coil tag) command sent.")
            else:
                trigger_cmd = 'WX,StartMarking=1\r'  # Default ON command
                print(f"[DEBUG] Sending laser ON command: {trigger_cmd}")
                if self.laser_control:
                    self.laser_control.send_command(trigger_cmd)
                    self.append_status_log("Manual: LASER ON (string command) sent.")
                else:
                    print("[WARNING] laser_control is not available to send ON command.")
        except Exception as e:
            print(f"[ERROR] Exception in handle_laser_on: {e}")
    def handle_laser_off(self, *args, **kwargs):
        print("[DEBUG] handle_laser_off called")
        """Turn the laser OFF in manual mode."""
        try:
            if hasattr(self.manual_control_panel, 'laser_control_mode_checkbox') and self.manual_control_panel.laser_control_mode_checkbox.isChecked():
                laser_off_addr = self.get_address_by_description('LASER OFF', 41)
                print(f"[DEBUG] Laser OFF (coil tag) -> address {laser_off_addr}, value False")
                result = self.modbus_io.write_output(laser_off_addr, False) if self.modbus_io else None
                print(f"[DEBUG] Write result: {result}")
                self.tag_manager.set_value(laser_off_addr, False)
                readback = self.tag_manager.get_value(laser_off_addr)
                print(f"[DEBUG] Readback after write: address {laser_off_addr}, value {readback}")
                self.append_status_log("Manual: LASER OFF (coil tag) command sent.")
            else:
                trigger_cmd = 'WX,StopMarking=1\r'  # Default OFF command
                print(f"[DEBUG] Sending laser OFF command: {trigger_cmd}")
                if self.laser_control:
                    self.laser_control.send_command(trigger_cmd)
                    self.append_status_log("Manual: LASER OFF (string command) sent.")
                else:
                    print("[WARNING] laser_control is not available to send OFF command.")
        except Exception as e:
            print(f"[ERROR] Exception in handle_laser_off: {e}")
    def handle_guide_on(self, *args, **kwargs):
        print("[DEBUG] handle_guide_on called")
        """Turn the guide ON in manual mode."""
        if self.laser_control:
            self.laser_control.send_command('3')
            self.append_status_log("Manual: GUIDE ON command sent.")
        else:
            self.append_status_log("Manual: GUIDE ON failed (no laser_control instance).")
    def handle_guide_off(self, *args, **kwargs):
        print("[DEBUG] handle_guide_off called")
        """Turn the guide OFF in manual mode."""
        if self.laser_control:
            self.laser_control.send_command('4')
            self.append_status_log("Manual: GUIDE OFF command sent.")
        else:
            self.append_status_log("Manual: GUIDE OFF failed (no laser_control instance).")
    def handle_cutter_up(self, *args, **kwargs):

        cut_up_addr = self.get_address_by_description('CYLINDEER FWD')
        cut_up_value = bool(self.tag_manager.get_value(cut_up_addr)) if cut_up_addr is not None else False
        if not cut_up_value:
            self.modbus_io.write_output(cut_up_addr, True)
            self.tag_manager.set_value(cut_up_addr, True)
    
        print("[DEBUG] handle_cutter_up called")
        """Move the cutter up in manual mode."""
        # TODO: Implement actual cutter up logic (e.g., set output coil)
        self.append_status_log("Manual: CUTTER UP command sent (implement hardware logic).")
    # def handle_cutter_down(self, *args, **kwargs):
    #     print("[DEBUG] handle_cutter_down called")
    #     """Move the cutter down in manual mode."""
    #     # TODO: Implement actual cutter down logic (e.g., set output coil)
        self.append_status_log("Manual: CUTTER DOWN command sent (implement hardware logic).")
    def handle_tape_fwd(self, *args, **kwargs):
        print("[DEBUG] handle_tape_fwd called")
        """Move the tape forward in manual mode."""
        # TODO: Implement actual tape forward logic (e.g., set output coil)
        self.append_status_log("Manual: TAPE FWD command sent (implement hardware logic).")
    def handle_tape_rev(self, *args, **kwargs):
        print("[DEBUG] handle_tape_rev called")
        """Move the tape in reverse in manual mode."""
        # TODO: Implement actual tape reverse logic (e.g., set output coil)
        self.append_status_log("Manual: TAPE REV command sent (implement hardware logic).")
    def handle_tape_cut(self, *args, **kwargs):
        print("[DEBUG] handle_tape_cut called")
        """Cut the tape in manual mode."""
        # TODO: Implement actual tape cut logic (e.g., set output coil)
        self.append_status_log("Manual: TAPE CUT command sent (implement hardware logic).")
    def handle_fume_on(self, *args, **kwargs):
        print("[DEBUG] handle_fume_on called")
        """Turn the fume extractor ON in manual mode."""
        # TODO: Implement actual fume on logic (e.g., set output coil)
        self.append_status_log("Manual: FUME ON command sent (implement hardware logic).")
    def handle_fume_off(self, *args, **kwargs):
        print("[DEBUG] handle_fume_off called")
        """Turn the fume extractor OFF in manual mode."""
        # TODO: Implement actual fume off logic (e.g., set output coil)
        self.append_status_log("Manual: FUME OFF command sent (implement hardware logic).")
    def handle_light_on(self, *args, **kwargs):
        print("[DEBUG] handle_light_on called")
        """Turn the light ON in manual mode."""
        light_on_addr = self.get_address_by_description('MAINTANCE LIGHT', 122)
        print(f"[DEBUG] Manual Write: LIGHT ON -> address {light_on_addr}, value True")
        result = self.modbus_io.write_output(light_on_addr, True) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(light_on_addr, True)
        readback = self.tag_manager.get_value(light_on_addr)
        print(f"[DEBUG] Readback after write: address {light_on_addr}, value {readback}")
        self.append_status_log("Manual: LIGHT ON command sent.")
    def handle_light_off(self, *args, **kwargs):
        print("[DEBUG] handle_light_off called")
        """Turn the light OFF in manual mode."""
        light_off_addr = self.get_address_by_description('MAINTANCE LIGHT', 122)
        print(f"[DEBUG] Manual Write: LIGHT OFF -> address {light_off_addr}, value False")
        result = self.modbus_io.write_output(light_off_addr, False) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(light_off_addr, False)
        readback = self.tag_manager.get_value(light_off_addr)
        print(f"[DEBUG] Readback after write: address {light_off_addr}, value {readback}")
        self.append_status_log("Manual: LIGHT OFF command sent.")
    def handle_ionizer_on(self, *args, **kwargs):
        print("[DEBUG] handle_ionizer_on called")
        """Turn the ionizer ON in manual mode."""
        # TODO: Implement actual ionizer on logic (e.g., set output coil)
        self.append_status_log("Manual: IONIZER ON command sent (implement hardware logic).")
    def handle_ionizer_off(self, *args, **kwargs):
        print("[DEBUG] handle_ionizer_off called")
        """Turn the ionizer OFF in manual mode."""
        ionizer_off_addr = self.get_address_by_description('IONIZER OFF', 125)
        print(f"[DEBUG] Manual Write: IONIZER OFF -> address {ionizer_off_addr}, value True")
        result = self.modbus_io.write_output(ionizer_off_addr, True) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(ionizer_off_addr, True)
        readback = self.tag_manager.get_value(ionizer_off_addr)
        print(f"[DEBUG] Readback after write: address {ionizer_off_addr}, value {readback}")
        self.append_status_log("Manual: IONIZER OFF command sent.")
    def handle_ac_on(self, *args, **kwargs):
        print("[DEBUG] handle_ac_on called")
        """Turn the AC ON in manual mode."""
        ac_on_addr = self.get_address_by_description('AC ON CMD', 120)
        print(f"[DEBUG] Manual Write: AC ON -> address {ac_on_addr}, value True")
        result = self.modbus_io.write_output(ac_on_addr, True) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(ac_on_addr, True)
        readback = self.tag_manager.get_value(ac_on_addr)
        print(f"[DEBUG] Readback after write: address {ac_on_addr}, value {readback}")
        self.append_status_log("Manual: AC ON command sent.")
    def handle_ac_off(self, *args, **kwargs):
        print("[DEBUG] handle_ac_off called")
        """Turn the AC OFF in manual mode."""
        ac_off_addr = self.get_address_by_description('AC OFF CMD', 121)
        print(f"[DEBUG] Manual Write: AC OFF -> address {ac_off_addr}, value True")
        result = self.modbus_io.write_output(ac_off_addr, True) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(ac_off_addr, True)
        readback = self.tag_manager.get_value(ac_off_addr)
        print(f"[DEBUG] Readback after write: address {ac_off_addr}, value {readback}")
        self.append_status_log("Manual: AC OFF command sent.")
    
    def handle_advance_pulse_position(self, *args, **kwargs):
        print("[DEBUG] handle_advance_pulse_position called")
        """Handle advance pulse position control in manual mode."""
        # Call the existing advance pulse position control logic
        # self._handle_advance_pulse_trigger()
        pass

    def handle_cutter_up(self, *args, **kwargs):
        
        print("[DEBUG] handle_cutter_up called")
        """Move the cutter up in manual mode."""
        cutter_up_addr = self.get_address_by_description('CUTTER REV OUT', 129)
        print(f"[DEBUG] Manual Write: CUTTER UP -> address {cutter_up_addr}, value True")
        result = self.modbus_io.write_output(cutter_up_addr, True) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(cutter_up_addr, True)
        readback = self.tag_manager.get_value(cutter_up_addr)
        print(f"[DEBUG] Readback after write: address {cutter_up_addr}, value {readback}")
        self.append_status_log("Manual: CUTTER UP command sent.")
        
        cutter_down_addr = self.get_address_by_description('CUTTER FWD OUT', 128)
        print(f"[DEBUG] Manual Write: CUTTER DOWN -> address {cutter_down_addr}, value True")
        result = self.modbus_io.write_output(cutter_down_addr, False) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(cutter_down_addr, False)
        readback = self.tag_manager.get_value(cutter_down_addr)
        print(f"[DEBUG] Readback after write: address {cutter_down_addr}, value {readback}")
        self.append_status_log("Manual: CUTTER DOWN command sent.")

    def handle_cutter_down(self, *args, **kwargs):
        print("[DEBUG] handle_cutter_down called")
        """Move the cutter down in manual mode."""
        cutter_down_addr = self.get_address_by_description('CUTTER FWD OUT', 128)
        print(f"[DEBUG] Manual Write: CUTTER DOWN -> address {cutter_down_addr}, value True")
        result = self.modbus_io.write_output(cutter_down_addr, True) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(cutter_down_addr, True)
        readback = self.tag_manager.get_value(cutter_down_addr)
        print(f"[DEBUG] Readback after write: address {cutter_down_addr}, value {readback}")
        self.append_status_log("Manual: CUTTER DOWN command sent.")


        cutter_up_addr = self.get_address_by_description('CUTTER REV OUT', 129)
        print(f"[DEBUG] Manual Write: CUTTER UP -> address {cutter_up_addr}, value True")
        result = self.modbus_io.write_output(cutter_up_addr, False) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(cutter_up_addr, False)
        readback = self.tag_manager.get_value(cutter_up_addr)
        print(f"[DEBUG] Readback after write: address {cutter_up_addr}, value {readback}")
        self.append_status_log("Manual: CUTTER UP command sent.")

    def handle_servo_fwd(self, *args, **kwargs):
        print("[DEBUG] handle_servo_fwd called")
        """Handle SERVO FWD tag activation - start positive jog."""
        try:
            if self.servo_control:
                pass
                # # Stop any existing jog first
                # self.servo_control.stop_jog()
                try:
                      # cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 86)
                      # cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
                      # cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 87)
                      # cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
                      # cutting_REED_DN = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 54)
                      # cutting_REED_DN_val= bool(self.tag_manager.get_value(cutting_REED_DN))
                      # if cutting_REED_DN_val:
                      #     self.modbus_io.write_output(cutting_addr_fwd, False)
                      #     self.tag_manager.set_value(cutting_addr_fwd, False)
                      #     self.modbus_io.write_output(cutting_addr_rev, True)
                      #     self.tag_manager.set_value(cutting_addr_rev, True)
                      #     # QMessageBox.warning(self, "else if condition error ",f"values={cutting_addr_fwd,cutting_addr_fwd_val,cutting_addr_rev,cutting_addr_rev_val}")
                      #     QMessageBox.warning(self, f"cutter is down from front{cutting_addr_fwd,cutting_addr_fwd_val,cutting_addr_rev_val,cutting_REED_DN_val}")
                      # # if cutting_REED_DN_val   :        
                     pass
                    #   self.cutting_addr_fwd2 = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 86)
                    #   self.cutting_addr_fwd_val2= bool(self.tag_manager.get_value(self.cutting_addr_fwd2))
                    #   self.cutting_addr_rev2 = self.tag_manager.get_address_by_description('CUTTER REV OUT', 87)
                    #   self.cutting_addr_rev_val2 = bool(self.tag_manager.get_value(self.cutting_addr_rev2))
                    #   self.cutting_REED_DN2 = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 54)
                    #   self.cutting_REED_DN_val2= bool(self.tag_manager.get_value(self.cutting_REED_DN2))
                    #   print(f"jogging forward error in manual mode cutter read val  ={self.cutting_REED_DN_val2} and addr={self.cutting_addr_fwd2} cut fw val ={self.cutting_addr_fwd_val2}") 
                    #   if self.cutting_REED_DN_val2 or self.cutting_addr_fwd_val2:
                    #           self.modbus_io.write_output(self.cutting_addr_fwd2, False)
                    #           self.tag_manager.set_value(self.cutting_addr_fwd2, False)
                    #           self.modbus_io.write_output(self.cutting_addr_rev2, True)
                    #           self.tag_manager.set_value(self.cutting_addr_rev2, True)
                    #   if  not self.cutting_REED_DN_val2:
                    #       return                                   
                    #   self.servo_control.jog(1)  # 1 for positive direction
                except Exception as e:
                     print(f"jogging forward error in manual mode ={e}") 
                # # Start positive jog
                # self.servo_control.jog(1)  # 1 for positive direction
                self.append_status_log("Manual: SERVO FWD - Positive jog started")
            else:
                self.append_status_log("Manual: SERVO FWD failed - no servo control")
        except Exception as e:
            self.append_status_log(f"Manual: SERVO FWD error - {str(e)}")

    def handle_servo_rev(self, *args, **kwargs):
        print("[DEBUG] handle_servo_rev called")
        """Handle SERVO REV tag activation - start negative jog."""
        try:
            if self.servo_control:
                pass
                # Stop any existing jog first
                # self.servo_control.stop_jog()
                
                # Start negative jog
                # self.servo_control.jog(0)  # 0 for negative direction
                self.append_status_log("Manual: SERVO REV - Negative jog started")
            else:
                self.append_status_log("Manual: SERVO REV failed - no servo control")
        except Exception as e:
            self.append_status_log(f"Manual: SERVO REV error - {str(e)}")

    def handle_tape_cut(self, *args, **kwargs):
        print("[DEBUG] handle_tape_cut called")
        """Cut the tape in manual mode."""
        tape_cut_addr = self.get_address_by_description('TAPE CUT', 134)
        print(f"[DEBUG] Manual Write: TAPE CUT -> address {tape_cut_addr}, value True")
        result = self.modbus_io.write_output(tape_cut_addr, True) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(tape_cut_addr, True)
        readback = self.tag_manager.get_value(tape_cut_addr)
        print(f"[DEBUG] Readback after write: address {tape_cut_addr}, value {readback}")
        self.append_status_log("Manual: TAPE CUT command sent.")

    def handle_fume_on(self, *args, **kwargs):
        print("[DEBUG] handle_fume_on called")
        """Turn the fume extractor ON in manual mode."""
        fume_on_addr = self.get_address_by_description('FUME ON', 135)
        print(f"[DEBUG] Manual Write: FUME ON -> address {fume_on_addr}, value True")
        result = self.modbus_io.write_output(fume_on_addr, True) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(fume_on_addr, True)
        readback = self.tag_manager.get_value(fume_on_addr)
        print(f"[DEBUG] Readback after write: address {fume_on_addr}, value {readback}")
        self.append_status_log("Manual: FUME ON command sent.")

    def handle_fume_off(self, *args, **kwargs):
        print("[DEBUG] handle_fume_off called")
        """Turn the fume extractor OFF in manual mode."""
        fume_off_addr = self.get_address_by_description('FUME OFF', 136)
        print(f"[DEBUG] Manual Write: FUME OFF -> address {fume_off_addr}, value True")
        result = self.modbus_io.write_output(fume_off_addr, True) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(fume_off_addr, True)
        readback = self.tag_manager.get_value(fume_off_addr)
        print(f"[DEBUG] Readback after write: address {fume_off_addr}, value {readback}")
        self.append_status_log("Manual: FUME OFF command sent.")

    def handle_ionizer_on(self, *args, **kwargs):
        print("[DEBUG] handle_ionizer_on called")
        """Turn the ionizer ON in manual mode."""
        ionizer_on_addr = self.get_address_by_description('IONIZER ON', 124)
        print(f"[DEBUG] Manual Write: IONIZER ON -> address {ionizer_on_addr}, value True")
        result = self.modbus_io.write_output(ionizer_on_addr, True) if self.modbus_io else None
        print(f"[DEBUG] Write result: {result}")
        self.tag_manager.set_value(ionizer_on_addr, True)
        readback = self.tag_manager.get_value(ionizer_on_addr)
        print(f"[DEBUG] Readback after write: address {ionizer_on_addr}, value {readback}")
        self.append_status_log("Manual: IONIZER ON command sent.")

    def append_status_log(self, message):
        if hasattr(self, 'status_log') and self.status_log is not None:
            self.status_log.append(f"<span style='color:#90ee90;'>STATUS:</span> {message}")
        else:
            print(f"[STATUS LOG] {message}")
    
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
        
        # Layout
        layout = QVBoxLayout(popup)
        
        # Title
        title_label = QLabel(popup_data['title'])
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet("font-size: 14px; font-weight: bold; margin-bottom: 10px;")
        layout.addWidget(title_label)
        
        # Message
        message_label = QLabel(popup_data['message'])
        message_label.setWordWrap(True)
        message_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(message_label)
        
        # Close button
        close_btn = QPushButton("OK")
        close_btn.clicked.connect(lambda: self._close_servo_popup(popup))
        layout.addWidget(close_btn)
        
        # Auto-close timer
        timer = QTimer(popup)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._close_servo_popup(popup))
        timer.start(3000)  # Auto-close after 3 seconds
        
        # Show popup
        popup.show()
        
    def _close_servo_popup(self, popup):
        """Close servo popup and show next one"""
        popup.close()
        popup.deleteLater()
        self.servo_popup_active = False
        
        # Show next popup if available
        QTimer.singleShot(500, self._show_next_servo_popup)
    
    def _show_debug_popup(self, title, message):
        """Show a debug popup dialog for step failures"""
        try:
            # Create popup dialog
            popup = QDialog(self)
            popup.setWindowTitle(f"DEBUG: {title}")
            popup.setFixedSize(400, 200)
            popup.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint)
            
            # Position in center of screen
            screen_geometry = QApplication.desktop().screenGeometry()
            popup_x = screen_geometry.center().x() - 200
            popup_y = screen_geometry.center().y() - 100
            popup.move(popup_x, popup_y)
            
            # Set debug style
            popup.setStyleSheet("""
                QDialog { background-color: #2b2b2b; border: 3px solid #ff6b35; border-radius: 10px; }
                QLabel { color: #ffffff; font-weight: bold; }
                QPushButton { background-color: #ff6b35; color: white; border: none; padding: 10px; border-radius: 6px; font-weight: bold; }
                QPushButton:hover { background-color: #e55a2b; }
            """)
            
            # Layout
            layout = QVBoxLayout(popup)
            
            # Title
            title_label = QLabel(f"🔍 {title}")
            title_label.setAlignment(Qt.AlignCenter)
            title_label.setStyleSheet("font-size: 16px; font-weight: bold; margin-bottom: 10px; color: #ff6b35;")
            layout.addWidget(title_label)
            
            # Message
            message_label = QLabel(message)
            message_label.setWordWrap(True)
            message_label.setAlignment(Qt.AlignCenter)
            message_label.setStyleSheet("font-size: 12px; margin: 10px; color: #ffffff;")
            layout.addWidget(message_label)
            
            # Close button
            close_btn = QPushButton("OK - Continue")
            close_btn.clicked.connect(popup.accept)
            layout.addWidget(close_btn)
            
            # Auto-close timer (5 seconds)
            timer = QTimer(popup)
            timer.setSingleShot(True)
            timer.timeout.connect(popup.accept)
            timer.start(5000)
            
            # Show popup
            popup.show()
            
        except Exception as e:
            print(f"Error showing debug popup: {e}")
    
    def _show_laser_popup(self, title, message, popup_type="info"):
        """Show laser-related popup in top-left corner"""
        try:
            # Add to queue
            self.laser_popup_queue.append({
                'title': title,
                'message': message,
                'type': popup_type,
                'timestamp': time.time()
            })
            
            # Show next popup if none active
            if not self.laser_popup_active:
                self._show_next_laser_popup()
                
        except Exception as e:
            print(f"Error adding laser popup to queue: {e}")
    
    def _show_next_laser_popup(self):
        """Show the next laser popup in the queue"""
        if not self.laser_popup_queue or self.laser_popup_active:
            return
            
        self.laser_popup_active = True
        popup_data = self.laser_popup_queue.pop(0)
        
        # Create popup dialog
        popup = QDialog(self)
        popup.setWindowTitle(popup_data['title'])
        popup.setFixedSize(350, 180)
        popup.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint)
        
        # Position in top-left corner
        screen_geometry = QApplication.desktop().screenGeometry()
        popup_x = screen_geometry.x() + 20
        popup_y = screen_geometry.y() + 20
        popup.move(popup_x, popup_y)
        
        # Set style based on type
        if popup_data['type'] == 'error':
            popup.setStyleSheet("""
                QDialog { background-color: #ffebee; border: 3px solid #f44336; border-radius: 10px; }
                QLabel { color: #c62828; font-weight: bold; }
                QPushButton { background-color: #f44336; color: white; border: none; padding: 10px; border-radius: 6px; font-weight: bold; }
                QPushButton:hover { background-color: #d32f2f; }
            """)
        elif popup_data['type'] == 'warning':
            popup.setStyleSheet("""
                QDialog { background-color: #fff3e0; border: 3px solid #ff9800; border-radius: 10px; }
                QLabel { color: #e65100; font-weight: bold; }
                QPushButton { background-color: #ff9800; color: white; border: none; padding: 10px; border-radius: 6px; font-weight: bold; }
                QPushButton:hover { background-color: #f57c00; }
            """)
        elif popup_data['type'] == 'success':
            popup.setStyleSheet("""
                QDialog { background-color: #e8f5e8; border: 3px solid #4caf50; border-radius: 10px; }
                QLabel { color: #2e7d32; font-weight: bold; }
                QPushButton { background-color: #4caf50; color: white; border: none; padding: 10px; border-radius: 6px; font-weight: bold; }
                QPushButton:hover { background-color: #388e3c; }
            """)
        else:  # info
            popup.setStyleSheet("""
                QDialog { background-color: #e3f2fd; border: 3px solid #2196f3; border-radius: 10px; }
                QLabel { color: #1565c0; font-weight: bold; }
                QPushButton { background-color: #2196f3; color: white; border: none; padding: 10px; border-radius: 6px; font-weight: bold; }
                QPushButton:hover { background-color: #1976d2; }
            """)
        
        # Layout
        layout = QVBoxLayout(popup)
        
        # Title with icon
        title_layout = QHBoxLayout()
        title_label = QLabel(popup_data['title'])
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet("font-size: 16px; font-weight: bold; margin-bottom: 10px;")
        title_layout.addWidget(title_label)
        layout.addLayout(title_layout)
        
        # Message
        message_label = QLabel(popup_data['message'])
        message_label.setWordWrap(True)
        message_label.setAlignment(Qt.AlignCenter)
        message_label.setStyleSheet("font-size: 12px; margin: 10px;")
        layout.addWidget(message_label)
        
        # Close button
        close_btn = QPushButton("OK")
        close_btn.clicked.connect(lambda: self._close_laser_popup(popup))
        layout.addWidget(close_btn)
        
        # Auto-close timer (longer for laser popups)
        timer = QTimer(popup)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._close_laser_popup(popup))
        
        # Different auto-close times based on type
        if popup_data['type'] == 'error':
            timer.start(8000)  # 8 seconds for errors
        elif popup_data['type'] == 'warning':
            timer.start(6000)  # 6 seconds for warnings
        elif popup_data['type'] == 'success':
            timer.start(4000)  # 4 seconds for success
        else:
            timer.start(5000)  # 5 seconds for info
        
        # Show popup
        popup.show()
        
    def _close_laser_popup(self, popup):
        """Close laser popup and show next one"""
        popup.close()
        popup.deleteLater()
        self.laser_popup_active = False
        
        # Show next popup if available
        QTimer.singleShot(500, self._show_next_laser_popup)
    
    def _wait_for_servo_connection(self, timeout=5.0):
        """
        Wait for servo connection to complete with timeout.
        
        Args:
            timeout (float): Maximum time to wait in seconds
            
        Returns:
            bool: True if connection successful, False if timeout or failed
        """
        try:
            if not self.servo_control:
                return False
                
            # Start connection attempt
            # self.servo_control.connect()
            
            # Wait for connection with timeout
            start_time = time.time()
            while time.time() - start_time < timeout:
                # Check if connection is established
                if hasattr(self.servo_control, 'is_connected'):
                    if self.servo_control.is_connected():
                        return True
                elif hasattr(self.servo_control, 'get_connection_status'):
                    if self.servo_control.get_connection_status():
                        return True
                else:
                    # Fallback: try to get any status that indicates connection
                    try:
                        # Try to get position or any servo property to test connection
                        if hasattr(self.servo_control, 'get_position'):
                            self.servo_control.get_position()
                            return True
                    except:
                        pass
                
                # Small delay to avoid busy waiting
                time.sleep(0.1)
                
            # Timeout reached
            return False
            
        except Exception as e:
            self.append_status_log(f"Error in _wait_for_servo_connection: {str(e)}")
            return False
    
    def _wait_for_servo_on(self, timeout=3.0):
        """
        Wait for servo to turn ON with timeout.
        
        Args:
            timeout (float): Maximum time to wait in seconds
            
        Returns:
            bool: True if servo ON successful, False if timeout or failed
        """
        try:
            if not self.servo_control:
                return False
                
            # Start servo ON attempt
            # self.servo_control.servo_on()
            
            # Wait for servo ON with timeout
            start_time = time.time()
            while time.time() - start_time < timeout:
                # Check if servo is ON
                if hasattr(self.servo_control, 'is_servo_on'):
                    if self.servo_control.is_servo_on():
                        return True
                elif hasattr(self.servo_control, 'get_servo_status'):
                    status = self.servo_control.get_servo_status()
                    if status and status.get('servo_on', False):
                        return True
                else:
                    # Fallback: try to get servo state
                    try:
                        if hasattr(self.servo_control, 'get_state'):
                            state = self.servo_control.get_state()
                            # State 1 typically means servo is ON and ready
                            if state == 1:
                                return True
                    except:
                        pass
                
                # Small delay to avoid busy waiting
                time.sleep(0.1)
                
            # Timeout reached
            return False
            
        except Exception as e:
            self.append_status_log(f"Error in _wait_for_servo_on: {str(e)}")
            return False
    def append_alarm_log(self, message, image_path=None):
        from datetime import datetime
        now = datetime.now().strftime('%H:%M:%S')
        self.status_log.append(f"<span style='color:#ff5555;'>ALARM:</span> {message}")
        # Add to alarm table
        self.alarms.append({'time': now, 'msg': message, 'status': 'Active', 'image': image_path})
        self.update_alarm_table()
        # Also show in main status bar if available
        main_win = self.window()
        if hasattr(main_win, 'statusBar'):
            main_win.statusBar().showMessage(f"ALARM: {message}", 10000)
        # Show popup notification with image
        self.show_alarm_notification_popup(message, image_path)
        # Show alarm bar (red for critical, yellow for warning)
        is_critical = True  # You can refine this logic based on alarm type
        self.show_alarm_bar(message, critical=is_critical)

    def append_modbus_log(self, message):
        self.status_log.append(f"<span style='color:#00bfff;'>MODBUS:</span> {message}")

    def update_alarm_table(self):
        self.alarm_table.setRowCount(len(self.alarms))
        for i, alarm in enumerate(self.alarms):
            self.alarm_table.setItem(i, 0, QTableWidgetItem(alarm['time']))
            self.alarm_table.setItem(i, 1, QTableWidgetItem(alarm['msg']))
            self.alarm_table.setItem(i, 2, QTableWidgetItem(alarm['status']))

    def show_alarm_details_popup(self, item):
        row = item.row()
        alarm = self.alarms[row]
        dlg = QDialog(self)
        dlg.setWindowTitle('Alarm Details')
        layout = QVBoxLayout(dlg)
        # Add image if available
        img_layout = QHBoxLayout()
        if alarm.get('image') and isinstance(alarm['image'], str):
            pixmap = QPixmap(alarm['image'])
            if not pixmap.isNull():
                img_label = QLabel()
                img_label.setPixmap(pixmap.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                img_layout.addWidget(img_label)
        else:
            # Default alarm icon
            img_label = QLabel()
            img_label.setPixmap(QPixmap('alarm_icon.png').scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            img_layout.addWidget(img_label)
        layout.addLayout(img_layout)
        layout.addWidget(QLabel(f"<b>Time:</b> {alarm['time']}<br><b>Message:</b> {alarm['msg']}<br><b>Status:</b> {alarm['status']}", parent=dlg))
        ack_btn = QPushButton('Acknowledge', dlg)
        ack_btn.clicked.connect(dlg.accept)
        layout.addWidget(ack_btn)
        dlg.exec_()

    # --- Alarm Notification Popup Queue ---
    _alarm_popup_queue = []
    _alarm_popup_active = False

    def show_alarm_notification_popup(self, message, image_path=None):
        # Show alarm popup at top right with image
        from PyQt5.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton
        dlg = QDialog(self)
        dlg.setWindowTitle('Alarm Notification')
        dlg.setWindowFlags(dlg.windowFlags() | Qt.FramelessWindowHint | Qt.Tool)
        dlg.setAttribute(Qt.WA_TranslucentBackground)
        layout = QHBoxLayout(dlg)
        # Add image (auto-detect if not provided)
        img_label = QLabel()
        if not image_path:
            # Try to find image by equipment/tag name in current folder
            import os
            for fname in os.listdir('.'):
                if fname.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp')) and any(word in fname.lower() for word in message.lower().split()):
                    image_path = fname
                    break
        if image_path:
            from PyQt5.QtGui import QPixmap
            pixmap = QPixmap(image_path)
            if not pixmap.isNull():
                img_label.setPixmap(pixmap.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        layout.addWidget(img_label)
        # Add message
        msg_label = QLabel(f"<b>ALARM:</b> {message}")
        msg_label.setStyleSheet('color: #fff; background: #c00; font-size: 16px; padding: 8px; border-radius: 8px;')
        layout.addWidget(msg_label)
        dlg.setModal(False)
        dlg.adjustSize()
        # Position at top right corner
        screen = QApplication.primaryScreen().availableGeometry()
        dlg_width = dlg.sizeHint().width()
        dlg_height = dlg.sizeHint().height()
        margin = 20
        x = screen.right() - dlg_width - margin
        y = screen.top() + margin
        dlg.move(x, y)
        dlg.show()
        # Auto-hide after 4 seconds
        QTimer.singleShot(4000, dlg.close)

    def _scroll_alarm_bar(self):
        # Simple marquee effect
        if self.alarm_bar_text:
            self.alarm_bar_text = self.alarm_bar_text[1:] + self.alarm_bar_text[0]
            self.alarm_bar.setText(self.alarm_bar_text)
            self.alarm_bar.setStyleSheet(f'background: {self.alarm_bar_color}; color: #fff; font-size: 16px; padding-left: 12px;')

    def show_alarm_bar(self, message, critical=True):
        self.alarm_bar_text = '   ' + message + '   '
        self.alarm_bar.setText(self.alarm_bar_text)
        self.alarm_bar_color = 'red' if critical else 'yellow'
        self.alarm_bar.setStyleSheet(f'background: {self.alarm_bar_color}; color: #fff; font-size: 16px; padding-left: 12px;')

    def _update_tower_lamp_blink(self):
        """Update tower lamp blink states based on alarm conditions.
        
        This function checks for critical alarms and updates the tower lamp states
        to reflect the current system status, including blinking for active alarms.
        """
        try:
            # Initialize critical alarm states for each color
            critical = {color: False for color in ['red', 'amber', 'green', 'blue', 'white']}
            
            # Check for active alarms from the alarm manager if available
            if hasattr(self, 'alarm_manager'):
                # Get all active critical alarms
                active_alarms = self.alarm_manager.get_active_alarms(include_acknowledged=False)
                
                for alarm in active_alarms:
                    if alarm.get('critical', False):
                        # Map alarm severity/type to lamp colors
                        alarm_name = alarm.get('name', '').upper()
                        if 'RED' in alarm_name:
                            critical['red'] = True
                        if any(x in alarm_name for x in ['AMBER', 'YELLOW', 'WARNING']):
                            critical['amber'] = True
                        if 'GREEN' in alarm_name:
                            critical['green'] = True
                        if 'BLUE' in alarm_name:
                            critical['blue'] = True
                        if 'WHITE' in alarm_name:
                            critical['white'] = True
            
            # Update both tower lamps with the critical states
            for color in critical:
                # Update lamp 1
                if hasattr(self, 'tower_lamp1_indicator'):
                    self.tower_lamp1_indicator.set_blinking(color, critical[color])
                # Update lamp 2
                if hasattr(self, 'tower_lamp2_indicator'):
                    self.tower_lamp2_indicator.set_blinking(color, critical[color])
            
            # Toggle blink state for visual effect if any critical alarm is active
            if any(critical.values()):
                if hasattr(self, 'tower_lamp1_indicator'):
                    self.tower_lamp1_indicator.set_blink_state(not getattr(self.tower_lamp1_indicator, 'blink_state', False))
                if hasattr(self, 'tower_lamp2_indicator'):
                    self.tower_lamp2_indicator.set_blink_state(not getattr(self.tower_lamp2_indicator, 'blink_state', False))
            
            # Update the lamp displays
            if hasattr(self, 'tower_lamp1_indicator') and hasattr(self.tower_lamp1_indicator, 'update'):
                self.tower_lamp1_indicator.update()
            if hasattr(self, 'tower_lamp2_indicator') and hasattr(self.tower_lamp2_indicator, 'update'):
                self.tower_lamp2_indicator.update()
                
        except Exception as e:
            print(f"[ERROR] Error in _update_tower_lamp_blink: {e}")
            # Fallback to default state if there's an error
            if hasattr(self, 'tower_lamp1_indicator'):
                self.tower_lamp1_indicator.set_blink_state(False)
            if hasattr(self, 'tower_lamp2_indicator'):
                self.tower_lamp2_indicator.set_blink_state(False)
        except Exception as e:
            print(f"[ERROR] Tower lamp blink logic: {e}")

    def closeEvent(self, event):
        if self.modbus_poller:
            self.modbus_poller.stop()
        
        # Stop advance pulse thread
        if hasattr(self, 'advance_pulse_thread'):
            self.advance_pulse_thread.stop()
            self.advance_pulse_thread.wait()  # Wait for thread to finish
        
        super().closeEvent(event)

    def _update_left_indicators(self):
        for w, tag_addr, label in self.left_indicator_items:
            val = self.tag_manager.get_value(tag_addr)
            if val is None:
                color = '#888'
                status = '?' 
            elif val:
                color = '#0c0'
                status = 'ON'
            else:
                color = '#c00'
                status = 'OFF'
            w.setText(f"{label}: <span style='color:{color};'><b>{status}</b></span>")
            w.setStyleSheet(f"color: #ccc; font-size: 11px;")

    def _handle_emg_stop_be(self):
        # Set BE EMERGENCY STOP coil (78) to True
        # Method 1: Direct hardware write
        if self.modbus_io:
            self.modbus_io.write_output(78, True)
            print(f"[DEBUG] Emergency Write: BE EMERGENCY STOP -> address 78, value True")
        
        # Method 2: Update tag manager
        self.tag_manager.set_value(78, True)
        QMessageBox.warning(self, 'EMERGENCY STOP', 'BE EMERGENCY STOP activated!')
        self._update_emg_stop_buttons()

    def _handle_emg_stop_panel(self):
        # Set PANEL EMERGENCY STOP coil (79) to True
        # Method 1: Direct hardware write
        if self.modbus_io:
            self.modbus_io.write_output(79, True)
            print(f"[DEBUG] Emergency Write: PANEL EMERGENCY STOP -> address 79, value True")
        
        # Method 2: Update tag manager
        self.tag_manager.set_value(79, True)
        QMessageBox.warning(self, 'EMERGENCY STOP', 'PANEL EMERGENCY STOP activated!')
        self._update_emg_stop_buttons()

    def _update_emg_stop_buttons(self):
        # Update button states based on tag values
        be_emg_addr = self.get_address_by_description('BE EMERGENCY STOP', 107)
        panel_emg_addr = self.get_address_by_description('PANEL EMERGENCY STOP', 109)
        ac_addr = self.get_address_by_description('AC', 81)
        
        be_active = bool(self.tag_manager.get_value(be_emg_addr))
        panel_active = bool(self.tag_manager.get_value(panel_emg_addr))
        
        if be_active:
            self.emg_stop_be_btn.setText('Emergency Stop (BE): ON')
            self.emg_stop_be_btn.setStyleSheet('background-color: darkred; color: white; font-weight: bold;')
        else:
            self.emg_stop_be_btn.setText('Emergency Stop (BE): OFF')
            self.emg_stop_be_btn.setStyleSheet('background-color: red; color: white; font-weight: bold;')
        if panel_active:
            self.emg_stop_panel_btn.setText('Emergency Stop (PANEL): ON')
            self.emg_stop_panel_btn.setStyleSheet('background-color: darkred; color: white; font-weight: bold;')
        else:
            self.emg_stop_panel_btn.setText('Emergency Stop (PANEL): OFF')
            self.emg_stop_panel_btn.setStyleSheet('background-color: red; color: white; font-weight: bold;')
        # Update AC button state
        # ac_active = bool(self.tag_manager.get_value(ac_addr))
        # if ac_active:
        #     self.ac_btn.setText('AC: ON')
        #     self.ac_btn.setStyleSheet('background-color: #0cc; color: #222; font-weight: bold;')
        #     self.ac_btn.setChecked(True)
        # else:
        #     self.ac_btn.setText('AC: OFF')
        #     self.ac_btn.setStyleSheet('background-color: #0ff; color: #222; font-weight: bold;')
        #     self.ac_btn.setChecked(False)

    def _log_manual_write(self, output_name, address, value):
        """
        Robust logging of manual write operations with comprehensive error handling.
        """
        try:
            # Get user information with fallbacks
            user = getattr(self.parent(), 'current_user', None)
            username = 'unknown'
            
            if user is None:
                username = 'not logged in'
            elif isinstance(user, dict):
                username = user.get('username', 'unknown')
            elif hasattr(user, 'username'):
                username = user.username
            else:
                username = str(user)[:20]  # Truncate if too long
            
            # Get timestamp
            try:
                import datetime
                timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            except Exception as e:
                print(f"[WARNING] Failed to get timestamp: {e}")
                timestamp = "unknown"
            
            # Create log message
            msg = f"[MANUAL WRITE] {timestamp} | User: {username} | Output: {output_name} | Address: {address} | Value: {value}"
            
            # Try to log to parent's log_message method
            try:
                if hasattr(self.parent(), 'log_message'):
                    self.parent().log_message(msg)
                else:
                    print(msg)
            except Exception as e:
                print(f"[WARNING] Failed to log to parent: {e}")
                print(msg)  # Fallback to console
                
        except Exception as e:
            # Ultimate fallback - just print basic info
            print(f"[ERROR] Failed to log manual write: {e}")
            print(f"[MANUAL WRITE] Output: {output_name} | Address: {address} | Value: {value}")

    def _toggle_output_coil(self, address, output_name=None, role_required=None):
        """
        Robust toggle output coil method that handles various failure scenarios gracefully.
        Always updates tag manager even if Modbus fails.
        """
        try:
            # Role-based access for critical outputs
            if role_required:
                # Get user information with fallbacks
                current_user = getattr(self.parent(), 'current_user', None)
                
                # Debug information collection
                debug_info = []
                debug_info.append(f"Role required: {', '.join(role_required)}")
                
                # Default to 'not logged in'
                user_role = 'not logged in'
                if current_user is None:
                    debug_info.append("User: not logged in (current_user is None)")
                elif isinstance(current_user, dict):
                    user_role = current_user.get('role', 'user')
                    debug_info.append(f"User role (dict key): {user_role}")
                elif hasattr(current_user, 'role'):
                    user_role = current_user.role
                    debug_info.append(f"User role (object attribute): {user_role}")
                else:
                    debug_info.append(f"User object type: {type(current_user)}")
                
                debug_info.append(f"Comparison: '{user_role}' in {role_required}")
                
                # Normalize comparison
                normalized_user_role = str(user_role).strip().lower()
                normalized_required = [str(r).strip().lower() for r in role_required]
                # Debug print for role check
                print(f"[DEBUG] current_user: {current_user}, user_role: '{user_role}', normalized_user_role: '{normalized_user_role}', normalized_required: {normalized_required}")
                if normalized_user_role not in normalized_required:
                    debug_message = "ACCESS DENIED DEBUG INFO:\n" + "\n".join(debug_info)
                    QMessageBox.warning(self, 
                                      "Access Denied", 
                                      f"Only {', '.join(role_required)} can operate this output.\n\n{debug_message}")
                    return
            
            # Validate address
            if not isinstance(address, (int, str)) or address is None:
                print(f"[ERROR] Invalid address: {address} for {output_name}")
                QMessageBox.warning(self, "Invalid Address", f"Invalid address {address} for {output_name}")
                return
            
            # Get current value with error handling
            try:
                current = self.tag_manager.get_value(address)
                if current is None:
                    # If no current value, default to False
                    current = False
                    print(f"[INFO] No current value for address {address}, defaulting to False")
            except Exception as e:
                print(f"[ERROR] Failed to get current value for address {address}: {e}")
                current = False
            
            new_value = not current
            print(f"[DEBUG] Toggling {output_name or f'Output {address}'} from {current} to {new_value}")
            
            # Try Modbus write with comprehensive error handling
            modbus_success = False
            modbus_error_msg = ""
            
            if self.modbus_io:
                try:
                    # Check if modbus_io is properly initialized
                    if not hasattr(self.modbus_io, 'write_output'):
                        modbus_error_msg = "ModbusIOUtil not properly initialized"
                        print(f"[WARNING] {modbus_error_msg}")
                    else:
                        # Attempt Modbus write
                        result = self.modbus_io.write_output(address, new_value)
                        modbus_success = result
                        
                        if result:
                            print(f"[SUCCESS] Modbus write successful for {output_name or address}: {new_value}")
                        else:
                            modbus_error_msg = "Modbus write returned False"
                            print(f"[WARNING] {modbus_error_msg} for {output_name or address}")
                            
                except Exception as e:
                    modbus_error_msg = f"Modbus exception: {str(e)}"
                    print(f"[ERROR] {modbus_error_msg} for {output_name or address}")
            else:
                modbus_error_msg = "No ModbusIOUtil instance available"
                print(f"[WARNING] {modbus_error_msg}")
            
            # Always update tag manager (like the working implementation)
            try:
                self.tag_manager.set_value(address, new_value)
                print(f"[SUCCESS] Tag manager updated for {output_name or address}: {new_value}")
            except Exception as e:
                print(f"[ERROR] Failed to update tag manager for {address}: {e}")
                QMessageBox.critical(self, "Tag Manager Error", 
                                   f"Failed to update tag manager for {output_name or address}: {e}")
                return
            
            # Log the manual write
            try:
                self._log_manual_write(output_name or f"Output {address}", address, new_value)
            except Exception as e:
                print(f"[WARNING] Failed to log manual write: {e}")
            
            # Update button state if it exists
            try:
                if hasattr(self, 'ac_btn') and output_name == 'AC':
                    self.ac_btn.setText(f'AC: {"ON" if new_value else "OFF"}')
                    self.ac_btn.setChecked(new_value)
                    if new_value:
                        self.ac_btn.setStyleSheet('background-color: #0f0; color: #222; font-weight: bold;')
                    else:
                        self.ac_btn.setStyleSheet('background-color: #0ff; color: #222; font-weight: bold;')
            except Exception as e:
                print(f"[WARNING] Failed to update button state: {e}")
            
            # Show appropriate message based on result
            if modbus_success:
                # Success message
                self.append_status_log(f"Manual: {output_name or f'Output {address}'} set to {'ON' if new_value else 'OFF'} (Modbus + Tag)")
            else:
                # Warning message for Modbus failure
                warning_msg = f"Manual: {output_name or f'Output {address}'} set to {'ON' if new_value else 'OFF'} (Tag only - Modbus failed: {modbus_error_msg})"
                self.append_status_log(warning_msg)
                
                # Show warning dialog for Modbus failures
                if self.modbus_io:  # Only show if we actually tried Modbus
                    QMessageBox.warning(self, "Modbus Warning", 
                                       f"Modbus write failed for {output_name or address}:\n{modbus_error_msg}\n\nTag was updated locally.")
            
        except Exception as e:
            error_msg = f"Unexpected error in _toggle_output_coil for {output_name or address}: {e}"
            print(f"[ERROR] {error_msg}")
            QMessageBox.critical(self, "Toggle Error", error_msg)

    def _toggle_tower_lamp(self, address, color, lamp):
        output_name = f"Tower Lamp {lamp} {color}"
        self._toggle_output_coil(address, output_name=output_name)

    def _toggle_emergency(self, address):
        self._toggle_output_coil(address, output_name="Emergency", role_required=["admin", "maintenance"])

    def _toggle_fume(self, address):
        self._toggle_output_coil(address, output_name="Fume Extractor")

    # Update all button connections to use these wrappers
    # Example:
    # btn.clicked.connect(lambda _, addr=address: self._toggle_fume(addr))
    # For emergency: btn.clicked.connect(lambda _, addr=address: self._toggle_emergency(addr))

    def _update_output_buttons(self):
        for label, (btn, addr) in self.output_buttons.items():
            state = bool(self.tag_manager.get_value(addr))
            btn.setChecked(state)
            # Change color based on ON/OFF (except Servo, Laser, Camera)
            if label.upper() not in ['SERVO', 'LASER', 'CAMERA']:
                if state:
                    btn.setStyleSheet(btn.styleSheet().replace('background: #888;', 'background: #0c0;').replace('background: #ccc;', 'background: #0c0;'))
                else:
                    btn.setStyleSheet(btn.styleSheet().replace('background: #0c0;', 'background: #888;').replace('background: #0c0;', 'background: #888;'))
            btn.setText(f'{label}: {"ON" if state else "OFF"}')

    def show_auto_mode_status(self, message):
        """Append a message to the Auto Mode Monitor."""
        self.auto_mode_monitor.append(message)

    def clear_auto_mode_monitor(self):
        self.auto_mode_monitor.clear()

    def _connect_auto_mode_monitor(self):
        """Connect auto_mode_controller status_update signal to the monitor."""
        if self.auto_mode and hasattr(self.auto_mode, 'signals') and hasattr(self.auto_mode.signals, 'status_update'):
            self.auto_mode.signals.status_update.connect(self.show_auto_mode_status)

    def _manual_marking_step_clicked(self, step):
        # ... (all the code inside)
        pass

    def _on_servo_status_update(self, status):
        """Central callback for servo status updates - updates all UI components"""
        try:
            # Update servo status indicators
            if hasattr(self, 'servo_status_label'):
                if status['connected']:
                    self.servo_status_label.setText("Servo: Connected")
                    self.servo_status_label.setStyleSheet("color: green;")
                else:
                    self.servo_status_label.setText("Servo: Disconnected")
                    self.servo_status_label.setStyleSheet("color: red;")
            
            # Update servo on/off status
            if hasattr(self, 'servo_on_label'):
                if status['servo_on']:
                    self.servo_on_label.setText("Servo ON")
                    self.servo_on_label.setStyleSheet("color: green;")
                else:
                    self.servo_on_label.setText("Servo OFF")
                    self.servo_on_label.setStyleSheet("color: red;")
            
            # Update position display
            if hasattr(self, 'servo_position_label'):
                self.servo_position_label.setText(f"Position: {status['position']:.2f}")
            
            # Update state display
            if hasattr(self, 'servo_state_label'):
                self.servo_state_label.setText(f"State: {status['state_name']}")
            
            # Emit signal for other components
            if hasattr(self, 'servo_status_changed'):
                self.servo_status_changed.emit(status)
                
        except Exception as e:
            print(f"Error in servo status update: {e}")

    # def tower_lamp2_update_mode_status(self):
    #     """Mirror Tower Lamp 1 values to Tower Lamp 2 using modbus_io.write"""
    #     try:
    #         # Define source and destination addresses
    #         lamp_mappings = {
    #             # Source: (tag_description, modbus_address)
    #             # Destination: (tag_description, modbus_address)
    #             ("TOWER LAMP 1 RED", 144): ("TOWER LAMP 2 RED", 98),
    #             ("TOWER LAMP 1 AMBER", 94): ("TOWER LAMP 2 AMBER", 99),
    #             ("TOWER LAMP 1 GREEN", 95): ("TOWER LAMP 2 GREEN", 100),
    #             ("TOWER LAMP 1 BLUE", 96): ("TOWER LAMP 2 BLUE", 101),
    #             ("TOWER LAMP 1 WHITE", 97): ("TOWER LAMP 2 WHITE", 102),
    #             ("TOWER LAMP 1 BUZZER", 149): ("TOWER LAMP 2 BUZZER", 107)
    #         }
    
    #         # Mirror each lamp color and buzzer
    #         for (src_desc, src_addr), (dest_desc, dest_addr) in lamp_mappings.items():
    #             try:
    #                 # Get value using tag manager
    #                 # value = self.tag_manager.get_value_by_description(src_desc)
    #                 value = bool(self.tag_manager.get_value(src_addr))
    #                 if value is not None:
    #                     # Write using modbus_io
    #                     if hasattr(self, 'modbus_io') and self.modbus_io:
    #                         self.modbus_io.write_output(dest_addr, value)
    #                         # self.modbus_io.write(dest_addr, value)
    #                     # Also update tag manager
    #                     # self.tag_manager.set_value_by_description(dest_desc, value)
    #                     self.tag_manager.set_value(dest_desc, value)
    #             except Exception as e:
    #                 self.append_status_log(f"Error mirroring {src_desc} to {dest_desc}: {e}")
    
    #     except Exception as e:
    #         self.append_status_log(f"Error in tower_lamp2_update_mode_status: {e}")
    

    # def _check_servo_tags(self):
             
    #     self.cutting_addr_fwd2 = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 86)
    #     self.cutting_addr_fwd_val2= bool(self.tag_manager.get_value(self.cutting_addr_fwd2))
    #     self.cutting_addr_rev2 = self.tag_manager.get_address_by_description('CUTTER REV OUT', 87)
    #     self.cutting_addr_rev_val2 = bool(self.tag_manager.get_value(self.cutting_addr_rev2))
    #     self.cutting_REED_DN2 = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 54)
    #     self.cutting_REED_DN_val2= bool(self.tag_manager.get_value(self.cutting_REED_DN2))
    #     # print(f"jogging forward error in manual mode cutter read val  ={cutting_REED_DN_val} and addr={cutting_addr_fwd} cut fw val ={cutting_addr_fwd_val}") 
    #     # if cutting_REED_DN_val2 or cutting_addr_fwd_val2:
    #     #         self.modbus_io.write_output(cutting_addr_fwd2, False)
    #     #         self.tag_manager.set_value(cutting_addr_fwd2, False)
    #     #         self.modbus_io.write_output(cutting_addr_rev2, True)
    #     #         self.tag_manager.set_value(cutting_addr_rev2, True)
    #     # if  not cutting_REED_DN_val2:
    #     #     return
    #     """Enhanced servo tag monitoring with connection checks, error handling, and popups."""
    #     try:                    
    #         if not hasattr(self, 'servo_fwd_addr2'):
    #                     self.servo_fwd_addr2 = None
    #         if not hasattr(self, 'servo_rev_addr2'):
    #                     self.servo_rev_addr2 = None
    #         if not hasattr(self, 'manual_mode__addr2'):
    #                     self.manual_mode__addr2 = None
    #         if not hasattr(self, 'manual_mode_on2'):
    #                     self.manual_mode_on2 = False                        
    #         if not hasattr(self, 'manual_mode__addr2'):
    #                     self.manual_mode__addr2 = None
            
    #         # Get addresses for SERVO FWD and SERVO REV tags


    #         # QMessageBox.warning(self, "cutter is down from frontvvvvvvvvvvvv")


    #              # # #Roll change Mode Active
    #         tag57 = self.get_address_by_description('Roll Change active',57)
    #         tag57_value = bool(self.tag_manager.get_value(tag57))
    #         tag61 = self.get_address_by_description('Roll Change FWD',61) # fwd
    #         tag62 = self.get_address_by_description('Roll Change REV',62) # Rev
    #         self.manual_mode_on2 = bool(self.tag_manager.get_value(self.manual_mode__addr2))
    #         if not hasattr(self, '_last_roll_change_mode_on'):
    #                 self._last_roll_change_mode_on = False
    #         if self.servo_fwd_addr2 is None or self.servo_rev_addr2 is None:
    #             return
    #         if not self.manual_mode_on2 :
    #             return

       
    #         # QMessageBox.warning(self, "main_loop","main_loop")
                                 
    #         if tag57_value and self.manual_mode_on2  : 
    #                 # QMessageBox.warning(self, "inside main if ","inside main if ")

    #              # Get current tag values
    #                 self.servo_fwd_value2 = bool(self.tag_manager.get_value(tag61))
    #                 self.servo_rev_value2 = bool(self.tag_manager.get_value(tag62))
    #                 if not self.servo_fwd_value2 and not self.servo_rev_value2 and self.servo_control.is_connected:
                        
    #                     self.servo_control.stop_jog()
    #                     self.append_status_log("Manual: Both SERVO FWD and SERVO REV true - Jog stopped (safety)")
    #                     self._show_servo_popup("Servo Safety", "Both FWD and REV active - Jog stopped for safety", "warning")
                            
    #                 # if self.servo_control.get_state() == 3 and  ( servo_rev_value2 or   servo_fwd_value2) :
    #                 #     self.servo_control.reset_error()  
    #                 # ✅ STOP SERVO JOG IMMEDIATELY WHEN BOTH ARE FALSE
    #                 if not self.servo_fwd_value2 and not self.servo_rev_value2 :
    #                     if hasattr(self, 'servo_control') and self.servo_control:
    #                         try: 
    #                             self.servo_control.stop_jog()
    #                             self.append_status_log("🛑 Servo jog stopped - both FWD and REV are false")
    #                         except Exception as e:
    #                             self.append_status_log(f"Error stopping servo jog: {str(e)}")
                    
    #                 # Store previous states to detect changes
    #                 if not hasattr(self, '_last_servo_fwd_state2'):
    #                     self._last_servo_fwd_state2 = False
    #                     self._last_servo_rev_state2 = False
                    
    #                 # Check if servo functions are being used
    #                 if self.servo_fwd_value2 or self.servo_rev_value2:
    #                     # Set flag that servo functions are being used
    #                     self._servo_functions_active2 = True
    #                 else:
    #                     # Reset flag when no servo tags are active
    #                     self._servo_functions_active2 = False
    #                     return  # Exit early if no servo functions are active
    #                 if not hasattr(self, 'servo_connected2'):
    #                     self.servo_connected2 = False
    #                 if not hasattr(self, 'servo_on2'):
    #                     self.servo_on2 = False
    #                 if not hasattr(self, 'servo_ready2'):
    #                     self.servo_ready2 = False
    #                 if not hasattr(self, 'servo_status2'):
    #                     self.servo_status2 = None
    #                 # ✅ IMPROVED: Get servo status from centralized ServoStatusManager
    #                 self.servo_connected2 = False
    #                 self.servo_on2 = False
    #                 self.servo_ready2 = False
                    
    #                 # Use centralized servo status manager instead of servo_monitor_tab
    #                 if hasattr(self, 'servo_status_manager') and self.servo_status_manager:
    #                     try:
    #                         self.servo_status2 = self.servo_status_manager.get_status()
    #                         self.servo_connected2 = self.servo_status2.get('connected', False)

    #                         self.servo_on2 = self.servo_status2.get('servo_on', False)
    #                         self.servo_ready2 = self.servo_status2.get('state', 0) == 1
    #                     except Exception as e:
    #                         self.append_status_log(f"Error getting servo status: {str(e)}")
    #                         # Fallback to direct servo control check
    #                         if hasattr(self, 'servo_control') and self.servo_control:
    #                             try:
    #                                 # ✅ FIXED: Call methods properly instead of accessing as properties
    #                                 self.servo_connected2 = self.servo_control.is_connected() if hasattr(self.servo_control, 'is_connected') else False
    #                                 self.servo_on2 = self.servo_control.is_servo_on() if hasattr(self.servo_control, 'is_servo_on') else False
    #                                 self.servo_ready2 = self.servo_control.get_state() == 1 if hasattr(self.servo_control, 'get_state') else False
    #                             except Exception as e2:
    #                                 self.append_status_log(f"Error checking servo control directly: {str(e2)}")
    #                                 self.servo_connected2 = False
    #                                 self.servo_on2 = False
    #                                 self.servo_ready2 = False
                    
    #                 # ✅ IMPROVED: Better connection status handling
    #                 current_time2 = time.time()
    #                 cooldown_passed2 = current_time2 - getattr(self, '_last_servo_connection_popup_time', 0) > getattr(self, '_servo_popup_cooldown', 2.0)
                    
    #                 # If not connected, try to connect (only show popup if functions are active and cooldown passed)
    #                 if not self.servo_control.is_connected:
    #                     # QMessageBox.warning(self, "servo if not ","inside main if ")
    #                     if cooldown_passed2:
    #                         self._last_servo_connection_popup_time = current_time2
                            
    #                         if True:  # Always execute auto-retry (checkbox validation disabled)
    #                             try:
    #                                 if self.servo_control:
    #                                     self.append_status_log("Auto-retry: Attempting servo connection...")
    #                                     self._show_servo_popup("Servo Connection", "Attempting auto-connection...", "warning")
                                        
    #                                     # ✅ IMPROVED: Wait for connection with timeout
    #                                     connection_success2 = self._wait_for_servo_connection(timeout=5.0)  # 5 second timeout
                                        
    #                                     if connection_success2:
    #                                         self.append_status_log("Auto-retry: Servo connection successful!")
    #                                         self._show_servo_popup("Servo Connected", "Auto-connection successful!", "info")
    #                                     else:
    #                                         self.append_status_log("Auto-retry: Servo connection timeout - will retry later")
    #                                         self._show_servo_popup("Servo Connection Timeout", "Connection attempt timed out. Will retry on next cycle.", "warning")
                                            
    #                             except Exception as e:
    #                                 self.append_status_log(f"Auto-retry: Servo connection failed - {str(e)}")
    #                                 self._show_servo_popup("Servo Connection Error", f"Auto-connection failed: {str(e)}", "error")
    #                         else:
    #                             self._show_servo_popup("Servo Not Connected", "Servo is not connected. Enable auto-retry or connect manually.", "warning")
    #                     return
                    
    #                 # If connected but not ON, try to turn ON
    #                 if self.servo_control.is_connected and not self.servo_on2:
    #                     if cooldown_passed2:
    #                         self._last_servo_connection_popup_time = current_time2
    #                         try:
    #                             if self.servo_control:
    #                                 self.append_status_log("Auto-retry: Turning servo ON...")
    #                                 self._show_servo_popup("Servo Power", "Turning servo ON...", "warning")
                                    
    #                                 # ✅ IMPROVED: Wait for servo ON with timeout
    #                                 servo_on_success2 = self._wait_for_servo_on(timeout=3.0)  # 3 second timeout
                                    
    #                                 if servo_on_success2:
    #                                     self.append_status_log("Auto-retry: Servo ON successful!")
    #                                     self._show_servo_popup("Servo ON", "Servo power ON successful!", "info")
    #                                 else:
    #                                     self.append_status_log("Auto-retry: Servo ON timeout - will retry later")
    #                                     self._show_servo_popup("Servo ON Timeout", "Servo ON attempt timed out. Will retry on next cycle.", "warning")
                                        
    #                         except Exception as e:
    #                             self.append_status_log(f"Auto-retry: Servo ON failed - {str(e)}")
    #                             self._show_servo_popup("Servo Power Error", f"Failed to turn servo ON: {str(e)}", "error")
    #                     return
                    
    #                 # If ON but not ready, check for errors
    #                 if self.servo_on2 and not self.servo_ready2:
    #                     # QMessageBox.warning(self, "servo if not3 ","inside main if ")
    #                     if cooldown_passed2:
    #                         self._last_servo_connection_popup_time = current_time2
    #                         try:
    #                             if self.servo_control:
    #                                 # Check for errors and clear them
    #                                 error_status2 = getattr(self.servo_control, 'get_error_status', lambda: False)()
    #                                 if error_status2:
    #                                     # self.servo_control.clear_error()
    #                                     self.servo_control.reset_error()
    #                                     self.append_status_log("Auto-retry: Cleared servo errors")
    #                                     self._show_servo_popup("Servo Error Cleared", "Servo errors have been cleared and reset.", "info")
    #                                 else:
    #                                     self._show_servo_popup("Servo Not Ready", "Servo is ON but not in ready state. Check servo status.", "warning")
    #                         except Exception as e:
    #                             self.append_status_log(f"Auto-retry: Error handling failed - {str(e)}")
    #                             self._show_servo_popup("Servo Error Handling", f"Failed to handle servo errors: {str(e)}", "error")
    #                     return
                    
    #                 # Now proceed with jog operations only if servo is ready
    #                 if self.servo_control.is_connected:
    #                         if not hasattr(self, 'fwd_changed2'):
    #                             self.fwd_changed2 = False
    #                         if not hasattr(self, 'rev_changed2'):
    #                             self.rev_changed2 = False
    #                         # Only log and act on state changes to avoid spam
    #                         self.fwd_changed2 = self.servo_fwd_value2 != self._last_servo_fwd_state2
    #                         self.rev_changed2 = self.servo_rev_value2 != self._last_servo_rev_state2
                            
    #                         if self.fwd_changed2 or self.rev_changed2:
    #                             self.append_status_log(f"Manual: SERVO FWD={self.servo_fwd_value2}, SERVO REV={self.servo_rev_value2}")
                            
    #                         # Check if both tags are false (stop condition)
    #                         if not self.servo_fwd_value2 and not self.servo_rev_value2:
    #                             # Both tags are false, stop jogging
    #                             if self.servo_control and (self.fwd_changed2 or self.rev_changed2):
    #                                 self.servo_control.stop_jog()
    #                                 self.append_status_log("Manual: Both SERVO FWD and SERVO REV false - Jog stopped")
                            
    #                         # Check if SERVO FWD is true (positive jog)
    #                         elif self.servo_fwd_value2 and not self.servo_rev_value2:
    #                             if self.servo_control:
    #                                 # ✅ FIXED: Always execute jog when FWD is true (not just on change)
    #                                 # Stop any existing jog first
    #                                 try:
    #                                     self.servo_control.stop_jog()    
    #                                      # cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 86)
    #                                      # cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
    #                                      # cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 87)
    #                                      # cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
    #                                      # cutting_REED_DN = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 54)
    #                                      # cutting_REED_DN_val= bool(self.tag_manager.get_value(cutting_REED_DN))
    #                                      # if cutting_REED_DN_val:
    #                                      #     self.modbus_io.write_output(cutting_addr_fwd, False)
    #                                      #     self.tag_manager.set_value(cutting_addr_fwd, False)
    #                                      #     self.modbus_io.write_output(cutting_addr_rev, True)
    #                                      #     self.tag_manager.set_value(cutting_addr_rev, True)
    #                                      #     # QMessageBox.warning(self, "else if condition error ",f"values={cutting_addr_fwd,cutting_addr_fwd_val,cutting_addr_rev,cutting_addr_rev_val}")
    #                                      #     QMessageBox.warning(self, f"cutter is down from front{cutting_addr_fwd,cutting_addr_fwd_val,cutting_addr_rev_val,cutting_REED_DN_val}")
    #                                      # # if cutting_REED_DN_val   :        
     
    #                                     #  cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 86)
    #                                     #  cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
    #                                     #  cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 87)
    #                                     #  cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
    #                                     #  cutting_REED_DN = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 54)
    #                                     #  cutting_REED_DN_val= bool(self.tag_manager.get_value(cutting_REED_DN))
    #                                     print(f"jogging cutter val  ={self.cutting_REED_DN_val2} and addr={self.cutting_addr_fwd2} cut fw val ={self.cutting_addr_fwd_val2}") 
    #                                     if self.cutting_REED_DN_val2 or self.cutting_addr_fwd_val2:
    #                                              self.modbus_io.write_output(self.cutting_addr_fwd2, False)
    #                                              self.tag_manager.set_value(self.cutting_addr_fwd2, False)
    #                                              self.modbus_io.write_output(self.cutting_addr_rev2, True)
    #                                              self.tag_manager.set_value(self.cutting_addr_rev2, True)

    #                                     if  not self.cutting_REED_DN_val2:
    #                                          self.servo_control.stop_jog()
    #                                         #  self.servo_control.jog(1)
    #                                          return 
    #                                         #  self.servo_control.stop_jog()
    #                                     else:
    #                                          self.servo_control.stop_jog()
    #                                 except Exception as e:
    #                                     print(f"jogging forward error in manual mode ={e}") 
    #                                 if fwd_changed2:
    #                                     self.append_status_log("Manual: SERVO FWD true - Positive jog started")
    #                                 else:
    #                                     self.append_status_log("Manual: SERVO FWD true - Positive jog continued")
                            
    #                         # Check if SERVO REV is true (negative jog)
    #                         elif self.servo_rev_value2 and not self.servo_fwd_value2:
    #                             if self.servo_control:
    #                                 # ✅ FIXED: Always execute jog when REV is true (not just on change)
    #                                 # Stop any existing jog first
    #                                 self.servo_control.stop_jog()
    #                                 # Start negative jog
    #                                 self.servo_control.jog(0)  # 0 for negative direction
    #                                 if rev_changed2:
    #                                     self.append_status_log("Manual: SERVO REV true - Negative jog started")
    #                                 else:
    #                                     self.append_status_log("Manual: SERVO REV true - Negative jog continued")
                            
    #                         # If both are true, stop jogging (safety measure)
    #                         if not self.servo_fwd_value2 and not  self.servo_rev_value2:
    #                             if self.servo_control and (self.fwd_changed2 or self.rev_changed2):
    #                                 self.servo_control.stop_jog()
    #                                 self.append_status_log("Manual: Both SERVO FWD and SERVO REV true - Jog stopped (safety)")
    #                                 self._show_servo_popup("Servo Safety", "Both FWD and REV active - Jog stopped for safety", "warning")
                            
    #                         # Update previous states
    #                         self._last_servo_fwd_state2 = self.servo_fwd_value2
    #                         self._last_servo_rev_state2 = self.servo_rev_value2
    #                 else:
    #                     # ✅ NEW: Log when servo is not ready for jog operations
    #                     if cooldown_passed2:
    #                         self.append_status_log(f"Manual: Servo not ready for jog - Connected: {servo_connected2}, ON: {servo_on2}, Ready: {servo_ready2}")
                    
    #         elif manual_mode_on:     
    #                 if not hasattr(self, 'servo_fwd_addr'):
    #                     self.servo_fwd_addr = None
    #                 if not hasattr(self, 'servo_rev_addr'):
    #                     self.servo_rev_addr = None
    #                 if not hasattr(self, 'servo_fwd_value'):
    #                     self.servo_fwd_value = False
    #                 if not hasattr(self, 'servo_rev_value'):
    #                     self.servo_rev_value = False                        
    #                 if not hasattr(self, 'manual_mode__addr'):
    #                     self.manual_mode__addr = None

    #                 self.servo_fwd_addr = self.get_address_by_description('SERVO FWD', 20)
    #                 self.servo_rev_addr = self.get_address_by_description('SERVO REV', 21)
    #                 self.manual_mode__addr = self.get_address_by_description('MANUAL', 16)
    #                 # Get current tag values
    #                 self.servo_fwd_value = bool(self.tag_manager.get_value(self.servo_fwd_addr))
    #                 self.servo_rev_value = bool(self.tag_manager.get_value(self.servo_rev_addr))
    #                 if not self.servo_fwd_value and not self.servo_rev_value and self.servo_control.is_connected:
                        
    #                     self.servo_control.stop_jog()
    #                     self.append_status_log("Manual: Both SERVO FWD and SERVO REV true - Jog stopped (safety)")
    #                     self._show_servo_popup("Servo Safety", "Both FWD and REV active - Jog stopped for safety", "warning")
                            
    #                 # if self.servo_control.get_state() == 3 and  ( servo_rev_value2 or servo_fwd_value2) :
    #                 #     self.servo_control.reset_error()  
    #                 # ✅ STOP SERVO JOG IMMEDIATELY WHEN BOTH ARE FALSE
    #                 print(f"joggingg1 forwa0000000777777777777  {self.servo_connected}  77777777777777777777777777777777777777700000000000000000000000000000000000000000")
    #                 if not self.servo_fwd_value and not self.servo_rev_value :
    #                     if hasattr(self, 'servo_control') and self.servo_control:
    #                         try: 
    #                             self.servo_control.stop_jog()
    #                             self.append_status_log("🛑 Servo jog stopped - both FWD and REV are false")
    #                         except Exception as e:
    #                             self.append_status_log(f"Error stopping servo jog: {str(e)}")
                    
    #                 # Store previous states to detect changes
    #                 if not hasattr(self, '_last_servo_fwd_state'):
    #                     self._last_servo_fwd_state = False
    #                     self._last_servo_rev_state = False
                    
    #                 # Check if servo functions are being used
    #                 if self.servo_fwd_value or self.servo_rev_value:
    #                     # Set flag that servo functions are being used
    #                     self._servo_functions_active = True
    #                 else:
    #                     # Reset flag when no servo tags are active
    #                     self._servo_functions_active = False
    #                     return  # Exit early if no servo functions are active
                    
    #                 # ✅ IMPROVED: Get servo status from centralized ServoStatusManager
    #                 if not hasattr(self, 'servo_connected3'):
    #                     self.servo_connected3 = False
    #                 if not hasattr(self, 'servo_on3'):
    #                     self.servo_on2 = False
    #                 if not hasattr(self, 'servo_ready3'):
    #                     self.servo_ready3 = False
    #                 if not hasattr(self, 'servo_status3'):
    #                     self.servo_status3 = None

    #                 self.servo_connected3 = False
    #                 self.servo_on3 = False
    #                 self.servo_ready3 = False
    #                 print(f"joggingg1 forwa0000000777777777777  {self.servo_connected3}  77777777777777777777777777777777777777700000000000000000000000000000000000000000")
    #                 # Use centralized servo status manager instead of servo_monitor_tab
    #                 if hasattr(self, 'servo_status_manager') and self.servo_status_manager:
    #                     try:
    #                         self.servo_status3 = self.servo_status_manager.get_status()
    #                         self.servo_connected3 = self.servo_status3.get('connected', False)
    #                         self.servo_on3 = self.servo_status3.get('servo_on', False)
    #                         self.servo_ready3 = self.servo_status3.get('state', 0) == 1
    #                         print(f"joggingg1 forwa0000000777777777777    77777777777777777777777777777777777777700000000000000000000000000000000000000000")
    #                     except Exception as e:
    #                         self.append_status_log(f"Error getting servo status: {str(e)}")
    #                         # Fallback to direct servo control check
    #                         if hasattr(self, 'servo_control') and self.servo_control:
    #                             try:
    #                                 print(f"joggingg1 forwa0000000777777777777    77777777777777777777777777777777777777700000000000000000000000000000000000000000")
                                   
    #                                 # ✅ FIXED: Call methods properly instead of accessing as properties
    #                                 self.servo_connected3 = self.servo_control.is_connected() if hasattr(self.servo_control, 'is_connected') else False
    #                                 self.servo_on3 = self.servo_control.is_servo_on() if hasattr(self.servo_control, 'is_servo_on') else False
    #                                 self.servo_ready3 = self.servo_control.get_state() == 1 if hasattr(self.servo_control, 'get_state') else False
    #                             except Exception as e2:
    #                                 print(f"joggingg1 forwa0000000777777777777      {      e2      }  77777777777777777777777777777777777777700000000000000000000000000000000000000000")
    #                                 self.append_status_log(f"Error checking servo control directly: {str(e2)}")
    #                                 self.servo_connected3 = False
    #                                 self.servo_on3 = False
    #                                 self.servo_ready3 = False
                    
    #                 # ✅ IMPROVED: Better connection status handling
    #                 current_time = time.time()
    #                 cooldown_passed = current_time - self._last_servo_connection_popup_time > self._servo_popup_cooldown
                    
    #                 # If not connected, try to connect (only show popup if functions are active and cooldown passed)
    #                 if not self.servo_control.is_connected:
    #                     if cooldown_passed:
    #                         self._last_servo_connection_popup_time = current_time
                            
    #                         if True:  # Always execute auto-retry (checkbox validation disabled)
    #                             try:
    #                                 if self.servo_control:
    #                                     self.append_status_log("Auto-retry: Attempting servo connection...")
    #                                     self._show_servo_popup("Servo Connection", "Attempting auto-connection...", "warning")
                                        
    #                                     # ✅ IMPROVED: Wait for connection with timeout
    #                                     connection_success = self._wait_for_servo_connection(timeout=5.0)  # 5 second timeout
                                        
    #                                     if connection_success:
    #                                         self.append_status_log("Auto-retry: Servo connection successful!")
    #                                         self._show_servo_popup("Servo Connected", "Auto-connection successful!", "info")
    #                                     else:
    #                                         self.append_status_log("Auto-retry: Servo connection timeout - will retry later")
    #                                         self._show_servo_popup("Servo Connection Timeout", "Connection attempt timed out. Will retry on next cycle.", "warning")
                                            
    #                             except Exception as e:
    #                                 print(f"joggingg122 forwa0000000777777777777      {      e2      }  77777777777777777777777777777777777777700000000000000000000000000000000000000000")
                                    
    #                                 self.append_status_log(f"Auto-retry: Servo connection failed - {str(e)}")
    #                                 self._show_servo_popup("Servo Connection Error", f"Auto-connection failed: {str(e)}", "error")
    #                         else:
    #                             self._show_servo_popup("Servo Not Connected", "Servo is not connected. Enable auto-retry or connect manually.", "warning")
    #                     return
                    
    #                 # If connected but not ON, try to turn ON
    #                 if self.servo_control.is_connected and not self.servo_on3:
    #                     if cooldown_passed:
    #                         self._last_servo_connection_popup_time = current_time
    #                         try:
    #                             if self.servo_control:
    #                                 self.append_status_log("Auto-retry: Turning servo ON...")
    #                                 self._show_servo_popup("Servo Power", "Turning servo ON...", "warning")
                                    
    #                                 # ✅ IMPROVED: Wait for servo ON with timeout
    #                                 servo_on_success = self._wait_for_servo_on(timeout=3.0)  # 3 second timeout
                                    
    #                                 if servo_on_success:
    #                                     self.append_status_log("Auto-retry: Servo ON successful!")
    #                                     self._show_servo_popup("Servo ON", "Servo power ON successful!", "info")
    #                                 else:
    #                                     self.append_status_log("Auto-retry: Servo ON timeout - will retry later")
    #                                     self._show_servo_popup("Servo ON Timeout", "Servo ON attempt timed out. Will retry on next cycle.", "warning")
                                        
    #                         except Exception as e:
    #                             print(f"joggingg133 forwa0000000777777777777      {      e2      }  77777777777777777777777777777777777777700000000000000000000000000000000000000000")
            
    #                             self.append_status_log(f"Auto-retry: Servo ON failed - {str(e)}")
    #                             self._show_servo_popup("Servo Power Error", f"Failed to turn servo ON: {str(e)}", "error")
    #                     return
                    
    #                 # If ON but not ready, check for errors
    #                 if self.servo_on3 and not self.servo_ready3 :
    #                     if cooldown_passed:
    #                         self._last_servo_connection_popup_time = current_time
    #                         try:
    #                             if self.servo_control:
    #                                 # pass
    #                                if self.servo_control.get_state() == 3 :
    #                                   self.servo_control.reset_error()
    #                                 # Check for errors and clear them
    #                                 # error_status = getattr(self.servo_control, 'get_error_status', lambda: False)()
    #                                 # if error_status:
    #                                 #     # self.servo_control.clear_error()
    #                                 #     self.servo_control.reset_error()
    #                                 #     self.append_status_log("Auto-retry: Cleared servo errors")
    #                                 #     self._show_servo_popup("Servo Error Cleared", "Servo errors have been cleared and reset.", "info")
    #                                 # else:
    #                                 #     self._show_servo_popup("Servo Not Ready", "Servo is ON but not in ready state. Check servo status.", "warning")
    #                         except Exception as e:
    #                             print(f"joggingg144 forwa0000000777777777777      {      e2      }  77777777777777777777777777777777777777700000000000000000000000000000000000000000")
                                    
    #                             self.append_status_log(f"Auto-retry: Error handling failed - {str(e)}")
    #                             self._show_servo_popup("Servo Error Handling", f"Failed to handle servo errors: {str(e)}", "error")
    #                     return
                    
    #                 # Now proceed with jog operations only if servo is ready
    #                 if self.servo_control.is_connected:
    #                         print(f"joggingg forwa000000000000000000000000000000000000000000000000")
    #                         # Only log and act on state changes to avoid spam
    #                         if not hasattr(self, 'fwd_changed'):
    #                             self.fwd_changed = False
    #                         if not hasattr(self, 'rev_changed'):
    #                             self.rev_changed = False

    #                         self.fwd_changed = self.servo_fwd_value != self._last_servo_fwd_state
    #                         self.rev_changed = self.servo_rev_value != self._last_servo_rev_state
                            
    #                         if self.fwd_changed or self.rev_changed:
    #                             self.append_status_log(f"Manual: SERVO FWD={self.servo_fwd_value}, SERVO REV={self.servo_rev_value}")
                            
    #                         # Check if both tags are false (stop condition)
    #                         if not self.servo_fwd_value and not self.servo_rev_value:
    #                             # Both tags are false, stop jogging
    #                             if self.servo_control and (self.fwd_changed or self.rev_changed):
    #                                 self.servo_control.stop_jog()
    #                                 self.append_status_log("Manual: Both SERVO FWD and SERVO REV false - Jog stopped")
                            
    #                         # Check if SERVO FWD is true (positive jog)
    #                         elif self.servo_fwd_value and not self.servo_rev_value and self.servo_control.is_connected:
    #                             if self.servo_control:
    #                                 print(f"joggingg forwa000000000000000000000000000000000000000000000000")
    #                                 # ✅ FIXED: Always execute jog when FWD is true (not just on change)
    #                                 # Stop any existing jog first
    #                                 self.servo_control.stop_jog()
    #                                 # Start positive jog
    #                                 try:
    #                                      # cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 86)
    #                                      # cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
    #                                      # cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 87)
    #                                      # cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
    #                                      # cutting_REED_DN = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 54)
    #                                      # cutting_REED_DN_val= bool(self.tag_manager.get_value(cutting_REED_DN))
    #                                      # if cutting_REED_DN_val:
    #                                      #     self.modbus_io.write_output(cutting_addr_fwd, False)
    #                                      #     self.tag_manager.set_value(cutting_addr_fwd, False)
    #                                      #     self.modbus_io.write_output(cutting_addr_rev, True)
    #                                      #     self.tag_manager.set_value(cutting_addr_rev, True)
    #                                      #     # QMessageBox.warning(self, "else if condition error ",f"values={cutting_addr_fwd,cutting_addr_fwd_val,cutting_addr_rev,cutting_addr_rev_val}")
    #                                      #     QMessageBox.warning(self, f"cutter is down from front{cutting_addr_fwd,cutting_addr_fwd_val,cutting_addr_rev_val,cutting_REED_DN_val}")
    #                                      # # if cutting_REED_DN_val   :        
     
    #                                     #  cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 86)
    #                                     #  cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
    #                                     #  cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 87)
    #                                     #  cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
    #                                     #  cutting_REED_DN = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 54)
    #                                     #  cutting_REED_DN_val= bool(self.tag_manager.get_value(cutting_REED_DN))
                                        
    #                                      print(f"joggingg forward ={e}")
    #                                      if self.cutting_REED_DN_val2 or self.cutting_addr_fwd_val2:
    #                                              self.modbus_io.write_output(self.cutting_addr_fwd2, False)
    #                                              self.tag_manager.set_value(self.cutting_addr_fwd2, False)
    #                                              self.modbus_io.write_output(self.cutting_addr_rev2, True)
    #                                              self.tag_manager.set_value(self.cutting_addr_rev2, True)

    #                                      if  not self.cutting_REED_DN_val2:
    #                                          self.servo_control.stop_jog()
    #                                         #  self.servo_control.jog(1)
    #                                          return 
    #                                         #  self.servo_control.stop_jog()
    #                                      else:
    #                                          self.servo_control.stop_jog()
    #                                     #     return                                   
    #                                              # 1 for positive direction
    #                                 except Exception as e:
    #                                     print(f"jogging forward error in manual mode ={e}")  
    #                                 if self.fwd_changed:
    #                                     self.append_status_log("Manual: SERVO FWD true - Positive jog started")
    #                                 else:
    #                                     self.append_status_log("Manual: SERVO FWD true - Positive jog continued")
                            
    #                         # Check if SERVO REV is true (negative jog)
    #                         elif self.servo_rev_value and not self.servo_fwd_value:
    #                             if self.servo_control:
    #                                 # ✅ FIXED: Always execute jog when REV is true (not just on change)
    #                                 # Stop any existing jog first
    #                                 self.servo_control.stop_jog()
    #                                 # Start negative jog
    #                                 self.servo_control.jog(0)  # 0 for negative direction
    #                                 if self.rev_changed:
    #                                     self.append_status_log("Manual: SERVO REV true - Negative jog started")
    #                                 else:
    #                                     self.append_status_log("Manual: SERVO REV true - Negative jog continued")
                            
    #                         # If both are true, stop jogging (safety measure)
    #                         if not self.servo_fwd_value and not self.servo_rev_value and self.servo_control.is_connected:
    #                             if self.servo_control and (self.fwd_changed or self.rev_changed):
    #                                 self.servo_control.stop_jog()
    #                                 self.append_status_log("Manual: Both SERVO FWD and SERVO REV true - Jog stopped (safety)")
    #                                 self._show_servo_popup("Servo Safety", "Both FWD and REV active - Jog stopped for safety", "warning")
                            
    #                         # Update previous states
    #                         self._last_servo_fwd_state = self.servo_fwd_value
    #                         self._last_servo_rev_state = self.servo_rev_value
    #                 else:
    #                     # ✅ NEW: Log when servo is not ready for jog operations
    #                     if cooldown_passed:
    #                         self.append_status_log(f"Manual: Servo not ready for jog - Connected: {servo_connected}, ON: {servo_on}, Ready: {servo_ready}")
                    
    #     except Exception as e:
    #         self.append_status_log(f"Manual: Servo tag monitor error - {str(e)}")
    #         self._show_servo_popup("Servo Monitor Error", f"Servo tag monitor error: {str(e)}", "error")
    #         QMessageBox.warning(self, f"servo tag error",f"servo  tag eror{str(e)}")
    #         print(f"jogging forward error---------------////////////////------------------------------------//////////////////{e}")
    def _check_servo_tags(self):
        return
        health = self.modbus_poller.get_polling_health()
        if health:
            self.modbus_health = health.get('ok')
            if not health.get('ok'):
                return
        self.cutting_addr_fwd2 = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 128)
        self.cutting_addr_fwd_val2= bool(self.tag_manager.get_value(self.cutting_addr_fwd2))
        self.cutting_addr_rev2 = self.tag_manager.get_address_by_description('CUTTER REV OUT', 129)
        self.cutting_addr_rev_val2 = bool(self.tag_manager.get_value(self.cutting_addr_rev2))
        self.cutting_REED_DN2 = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 75)
        self.cutting_REED_DN_val2= bool(self.tag_manager.get_value(self.cutting_REED_DN2))    
        self.cutting_addr_fwd3 = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 128)
        self.cutting_addr_fwd_val3= bool(self.tag_manager.get_value(self.cutting_addr_fwd3))
        self.cutting_addr_rev3 = self.tag_manager.get_address_by_description('CUTTER REV OUT', 129)
        self.cutting_addr_rev_val3 = bool(self.tag_manager.get_value(self.cutting_addr_rev3))
        self.cutting_REED_DN3 = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 54)
        self.cutting_REED_DN_val3 = bool(self.tag_manager.get_value(self.cutting_REED_DN3))
        # print(f"jogging forward error in manual mode cutter read val  ={cutting_REED_DN_val} and addr={cutting_addr_fwd} cut fw val ={cutting_addr_fwd_val}") 
        """Enhanced servo tag monitoring with connection checks, error handling, and popups."""
        try:                    

 
            if not hasattr(self, 'manual_mode_on2'):
                        self.manual_mode_on2 = False                        
            if not hasattr(self, 'manual_mode__addr2'):
                        self.manual_mode__addr2 = None
            if not hasattr(self, 'stop_signal_given'):
                        self.stop_signal_given = False                        
          
            # Get addresses for SERVO FWD and SERVO REV tags


            # QMessageBox.warning(self, "cutter is down from frontvvvvvvvvvvvv")
            if not hasattr(self, 'tag57addr'):
                        self.tag57addr = None
            if not hasattr(self, 'tag57_value'):
                        self.tag57_value =False
            if not hasattr(self, 'tag62addr'):
                        self.tag62addr = None
            if not hasattr(self, 'tag62value'):
                        self.tag62value = False  
            if not hasattr(self, 'tag61addr'):
                        self.tag61addr = None
            if not hasattr(self, 'tag62value'):
                        self.tag61value = False 



            if not hasattr(self, 'tag20addr'):
                        self.tag20addr = None
            if not hasattr(self, 'tag20value'):
                        self.tag20value = False  
            if not hasattr(self, 'tag21addr'):
                        self.tag21addr = None
            if not hasattr(self, 'tag21value'):
                        self.tag21value = False 
                        
            if self.servo_control.wait_for_connect:
                return
            if self.servo_control.is_connected and self.servo_control is not None :
                    if not self.servo_control.is_servo_on:
                        return
                    # servo_ready_state = self._check_servo_ready()
                    # if not servo_ready_state:
                    #     # self.emit_step_status("servo_move", False, "Servo not ready - safety checks failed")
                    #     # self._servo_moving_for_joint = False
                    #     return
                    # ==================adress ==========================
                    self.tag20addr = self.get_address_by_description('SERVO REV', 20)
                    self.tag21addr = self.get_address_by_description('SERVO FWD', 21)
                    self.manual_mode__addr2 = self.get_address_by_description('MANUAL', 16)
                    auto_mode_addr = self.tag_manager.get_address_by_description('AUTO', 17)
           
                    auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))


                    self.tag57addr = self.get_address_by_description('Roll Change active',57)
                    self.tag61addr = self.get_address_by_description('Roll Change REV',61) # fwd
                    self.tag62addr = self.get_address_by_description('Roll Change FWD',62) # Rev

                    # ==================values ==========================

                    self.manual_mode_on2 = bool(self.tag_manager.get_value(self.manual_mode__addr2))
                    self.tag21value = bool(self.tag_manager.get_value(self.tag21addr))
                    self.tag20value = bool(self.tag_manager.get_value(self.tag20addr))
                    self.tag57_value = bool(self.tag_manager.get_value(self.tag57addr))
                    self.tag61_value = bool(self.tag_manager.get_value(self.tag61addr))
                    self.tag62_value = bool(self.tag_manager.get_value(self.tag62addr))
                    print(f"[][][[][][[][[][[]][]]]] tag20value =={self.tag20value}  tag21value =  {self.tag21value} tag57_value == {self.tag57_value}  tag61_value =={self.tag61_value}  tag62_value == {self.tag62_value}")
       
                    
                                         
                    if self.tag57_value and self.manual_mode_on2 and not auto_mode_on  :

                        if self.servo_control.is_connected : 
                            # QMessageBox.warning(self, "inside main if ","inside main if ")
                            if  self.tag61_value and not self.tag62_value:

                                        self.servo_control.stop_jog()
                                        self.servo_control.jog(1)
                                        # self.stop_signal_given = False
                                        return
                                


                            elif self.tag62_value and not self.tag61_value :

                                if self.cutting_REED_DN_val3 or self.cutting_addr_fwd_val3:
                                           self.modbus_io.write_output(self.cutting_addr_fwd3, False)
                                           self.tag_manager.set_value(self.cutting_addr_fwd3, False)
                                           self.modbus_io.write_output(self.cutting_addr_rev3, True)
                                           self.tag_manager.set_value(self.cutting_addr_rev3, True)

                                if  not self.cutting_REED_DN_val3:
                                    self.servo_control.stop_jog()
                                    self.servo_control.jog(0)
                                    # self.stop_signal_given = False
                                else:   
                                    self.servo_control.stop_jog() 
                                    
                            else : 
                                self.servo_control.stop_jog()  
                        else:
                            print("servo not connected") 

                    elif self.manual_mode_on2 and not self.tag57_value and not auto_mode_on:     
    
                        if self.servo_control.is_connected :    
                            if  self.tag21value and  not self.tag20value:
                                    
                                if self.cutting_REED_DN_val2 or self.cutting_addr_fwd_val2:
                                           self.modbus_io.write_output(self.cutting_addr_fwd2, False)
                                           self.tag_manager.set_value(self.cutting_addr_fwd2, False)
                                           self.modbus_io.write_output(self.cutting_addr_rev2, True)
                                           self.tag_manager.set_value(self.cutting_addr_rev2, True)

                                if  not self.cutting_REED_DN_val2:
                                    self.servo_control.stop_jog()
                                    self.servo_control.jog(0)
                                    # self.stop_signal_given = False
                                else:   
                                    self.servo_control.stop_jog()  

                            elif not self.tag21value and  self.tag20value :

                                    self.servo_control.stop_jog()
                                    self.servo_control.jog(1)
                                    # self.stop_signal_given = False
                            else : 
                                # if not self.stop_signal_given 
                                   self.servo_control.stop_jog()  
                                #    self.stop_signal_given = True
                        else:
                            print("servo not connected")    
            else:
                return                   
                        
  
        except Exception as e:
            self.append_status_log(f"Manual: Servo tag monitor error - {str(e)}")
            self._show_servo_popup("Servo Monitor Error", f"Servo tag monitor error: {str(e)}", "error")
            # QMessageBox.warning(self, f"servo tag error",f"servo  tag eror{str(e)}")
            print(f"jogging forward error---------------////////////////------------------------------------//////////////////{e}")
            return

    def _check_servo_ready(self):
        """Check if servo is ready for operation - enhanced with connection and servo ON checks"""
        try:
            if hasattr(self, 'servo_control') and self.servo_control:
                # Step 1: Check if servo is connected
                if self.servo_control.is_connected:
                   self.servo_connecting = False
                   

                if not self.servo_control.is_connected:
                    self.append_status_log("Servo not connected - attempting connection...")
                    try:
                          if self.servo_connecting == False:
                          # Try to connect to servo
                            #  self.servo_control.connect()
                             self.servo_connecting = True


                          if self.servo_control.is_connected:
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
                if  self.servo_control.reconnect_dev == False:
                   if  self.servo_control.is_servo_on:
                       state = self.servo_control.get_state()
                       if state == 1 :  # Ready state
                           return True
                       elif state == 3 or state == 0:
                           self.servo_control.reset_error()
                        #    self.servo_control.servo_on(True)
                        #    self.servo_control.reconnect_dev = True
                        #    self.servo_control.wait_for_connect = False
                           state_name = self.servo_control.get_state_name()
   
                           self.append_status_log(f"Servo not ready - current state: {state_name} (code: {state})")
                           return False

                    
                # if servo_state == 0 or servo_state  == 3 or servo_state  == 11 :
                #      error_msg = f"Servo not in ready state (current: {servo_state}) - attempting reset"
                #      self._show_servo_popup("Servo State", error_msg, "warning")
                #      self.servo_control.reconnect_dev = True
                #      self.servo_control.wait_for_connect = False
                #      try:
                #         #  self.servo_control.__init__(0,0)
                #         #  self.self.servo_control.connect()
                          
                #         #  self.servo_control.reset()
                #         #  QTimer.singleShot(2000, lambda: self._check_servo_state_after_reset())
                #          return False  # Will re-check after reset
                #      except Exception as e:
                #          error_msg = f"Failed to reset servo: {str(e)}"
                #          self._show_servo_popup("Reset Failed", error_msg, "error")
                #          return False                       
            else:
                self.append_status_log("No servo control available")
                return False
        except Exception as e:
            self.append_status_log(f"Error checking servo ready: {e}")
            return False

    def _check_manual_do_triggers(self):
        # Called by timer to check for DO edge triggers
        for address, handler in self._manual_do_map.items():
            value = self.tag_manager.get_value(address)
            last_value = self._manual_last_do_states.get(address, False)
            
            # Update button color based on input value
            if address in self._manual_do_button_map:
                button_name = self._manual_do_button_map[address]
                if value:
                    # Input is True - set button to green
                    self.button_color_changed.emit(button_name, 'green')
                else:
                    # Input is False - reset button to default
                    self.button_color_changed.emit(button_name, 'default')
            
            if value and not last_value:
                # Rising edge detected
                
                # Use the same guard functions as software UI buttons
                # Create guarded handler based on address
                # Check if this is a laser-related operation by looking at the button name
                button_name = self._manual_do_button_map.get(address, "")
                if "LASER" in button_name:  # LASER operations - use laser_marking_guarded
                    guarded_handler = self.laser_marking_guarded(handler)
                else:  # All other operations - use manual_mode_guarded
                    guarded_handler = self.manual_mode_guarded(handler)
                
                # Execute the guarded handler (same as software UI)
                try:
                    guarded_handler()
                    self.append_status_log(f"Hardware input triggered: Address {address}")
                except Exception as e:
                    print(f"[ERROR] Hardware input failed at address {address}: {e}")
                    self.append_status_log(f"Hardware input failed: Address {address} - {e}")
                
            self._manual_last_do_states[address] = value
        

    

    

    # --- Compact Label Counting Methods ---
    
    def on_compact_basis_changed(self, text):
        """Handle compact counting basis change."""
        if "Collection Tray" in text:
            self.compact_counting_basis = "collection_tray"
        elif "Laser Marking" in text:
            self.compact_counting_basis = "laser_marking"
        elif "Laser Complete" in text:
            self.compact_counting_basis = "laser_complete"
            
    def on_compact_fail_method_changed(self, text):
        """Handle compact fail detection method change."""
        if "Laser Error" in text:
            self.compact_fail_detection_method = "laser_error"
        elif "Laser Warning" in text:
            self.compact_fail_detection_method = "laser_warning"
        elif "Camera Error" in text:
            self.compact_fail_detection_method = "camera_error"
            
    def update_compact_counts(self):
        """Update compact counts based on sensor states."""
        if not self.tag_manager:
            return
            
        try:
            # Get current sensor states
            collection_tray = bool(self.tag_manager.get_value(self.get_address_by_description('COLLECTION TRAY', 37)))  # Collection tray sensor
            laser_marking = bool(self.tag_manager.get_value(self.get_address_by_description('LASER MARKING', 69)))    # Laser marking active
            laser_complete = bool(self.tag_manager.get_value(self.get_address_by_description('LASER MARKING COMPLETE', 70)))   # Laser marking complete
            laser_error = bool(self.tag_manager.get_value(self.get_address_by_description('LASER CONTROLLER ERROR', 43)))      # Laser controller error
            laser_warning = bool(self.tag_manager.get_value(self.get_address_by_description('LASER CONTROLLER WARNING', 67)))    # Laser controller warning
            camera_error = bool(self.tag_manager.get_value(self.get_address_by_description('CAMERA ERROR', 34)))     # Camera error
            
            # Check for fail conditions
            fail_condition = False
            if self.compact_fail_detection_method == "laser_error" and laser_error:
                fail_condition = True
            elif self.compact_fail_detection_method == "laser_warning" and laser_warning:
                fail_condition = True
            elif self.compact_fail_detection_method == "camera_error" and camera_error:
                fail_condition = True
            
            # Check for count trigger based on selected basis
            count_triggered = False
            
            if self.compact_counting_basis == "collection_tray":
                # Count on rising edge of collection tray sensor
                if collection_tray and not self.compact_last_collection_tray_state:
                    count_triggered = True
                self.compact_last_collection_tray_state = collection_tray
                
            elif self.compact_counting_basis == "laser_marking":
                # Count on rising edge of laser marking
                if laser_marking and not self.compact_last_laser_marking_state:
                    count_triggered = True
                self.compact_last_laser_marking_state = laser_marking
                
            elif self.compact_counting_basis == "laser_complete":
                # Count on rising edge of laser complete
                if laser_complete and not self.compact_last_laser_complete_state:
                    count_triggered = True
                self.compact_last_laser_complete_state = laser_complete
            
            # Update counts if triggered
            if count_triggered:
                self.compact_total_count_val += 1
                if fail_condition:
                    self.compact_fail_count_val += 1
                    
                # Update display
                self.compact_total_count.setText(str(self.compact_total_count_val))
                self.compact_fail_count.setText(str(self.compact_fail_count_val))
                self.compact_success_count.setText(str(self.compact_total_count_val - self.compact_fail_count_val))
                
        except Exception as e:
            print(f"[ERROR] Error updating compact label counts: {e}")
            
    def reset_compact_counts(self):
        """Reset all compact counts to zero."""
        self.compact_total_count_val = 0
        self.compact_fail_count_val = 0
        self.compact_total_count.setText("0")
        self.compact_fail_count.setText("0")
        self.compact_success_count.setText("0")
        
        # Reset sensor state tracking
        self.compact_last_collection_tray_state = False
        self.compact_last_laser_marking_state = False
        self.compact_last_laser_complete_state = False

    def _update_timers_panel(self):
        """
        Periodically update the TimersPanel with running times, stop reason, and troubleshoot time.
        Now also updates manual stop reason and stopped stage for both auto and manual modes.
        """
        # Determine current mode states
        manual_mode_addr = self.get_address_by_description('MANUAL', 16)
        auto_mode_addr = self.get_address_by_description('AUTO', 17)
        manual_mode_on = bool(self.tag_manager.get_value(manual_mode_addr))  # HOME POSITION (manual mode input)
        auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))    # AUTO (auto mode input)
        now = time.time()
        if not hasattr(self, '_last_time_update'):
            self._last_time_update = now
        dt = now - self._last_time_update
        self._last_time_update = now
        # Update running times
        # NOTE: do not add time here directly; accumulation is done on cycle start/stop via _on_mode_running_changed
        # However, keep clocks active (no accumulation) while running to show live elapsed in next refresh
        try:
            now = time.time()
            if hasattr(self, '_run_clock'):
                if self._run_clock.get('auto') is not None:
                    self.timers_panel.update_time('auto', fmt(self._auto_mode_running_time + (now - self._run_clock['auto'])))
                else:
                    self.timers_panel.update_time('auto', fmt(self._auto_mode_running_time))
                if self._run_clock.get('manual') is not None:
                    self.timers_panel.update_time('manual', fmt(self._manual_mode_running_time + (now - self._run_clock['manual'])))
                else:
                    self.timers_panel.update_time('manual', fmt(self._manual_mode_running_time))
        except Exception:
            pass
        self._total_running_time = self._auto_mode_running_time + self._manual_mode_running_time
        # Format times
        def fmt(sec):
            h = int(sec // 3600)
            m = int((sec % 3600) // 60)
            s = int(sec % 60)
            return f"{h:02}:{m:02}:{s:02}"
        # --- Determine stop reasons and stages for both modes ---
        interlock_list = [
            ("TESA TAPE DETECTION SENSOR", 36),
            ("CUTTER COVER SENSOR", 38),
            ("HOME POSITION", 20),
            ("LASER CONTROLLER ERROR", 43),
            ("FUME EXTRACTOR READY", 46),
            ("CONTROLLER AC FEEDBACK", 1),
            ("LASER HEAD AC FEEDBACK", 2),
            ("MODULAR IO POWER 24VDC", 10),
            ("SURGE ARRESTER FEEDBACK", 0),
            ("MES HIGH", 32),
            ("EMERGENCY 1", 27),
            ("EMERGENCY 2", 31),
            ("SMOKE DETECTOR ALARM", 33),
        ]
        # Auto mode stop reason/stage
        auto_stop_reason = getattr(self.auto_mode, 'last_stop_reason', None) if self.auto_mode else None
        auto_stopped_stage = None
        if not auto_mode_on:
            for desc, addr in interlock_list:
                val = self._get_interlock_value(addr)
                if not val:
                    auto_stopped_stage = desc
                    break
            if not auto_stopped_stage:
                auto_stopped_stage = "IDLE"
        else:
            auto_stopped_stage = "-"
        # Manual mode stop reason/stage
        manual_stop_reason = None
        manual_stopped_stage = None
        if not manual_mode_on:
            for desc, addr in interlock_list:
                val = self._get_interlock_value(addr)
                if not val:
                    manual_stopped_stage = desc
                    break
            if not manual_stopped_stage:
                manual_stopped_stage = "IDLE"
        else:
            manual_stopped_stage = "-"
        # For manual stop reason, you may want to use the same as stopped_stage, or customize further
        manual_stop_reason = manual_stopped_stage
        # Detect overall stopped state and reason (for legacy field)
        stopped = not auto_mode_on and not manual_mode_on
        stopped_reason = "-"
        if stopped:
            reason = None
            for desc, addr in interlock_list:
                val = self._get_interlock_value(addr)
                if not val:
                    reason = desc
                    break
            stopped_reason = reason if reason else "IDLE"
        # Update stopped reason and troubleshoot time
        if stopped:
            if self._last_stopped_time is None:
                self._last_stopped_time = now
                self._troubleshoot_time = 0.0
                self._last_stopped_reason = stopped_reason
            else:
                self._troubleshoot_time = now - self._last_stopped_time
        else:
            self._last_stopped_time = None
            self._troubleshoot_time = 0.0
            self._last_stopped_reason = "-"
        # --- Update TimersPanel ---
        # Times are updated earlier with live delta; keep total as sum below
        self.timers_panel.update_time('total', fmt(self._total_running_time))
        self.timers_panel.update_time('stopped_reason', self._last_stopped_reason)
        self.timers_panel.update_time('troubleshoot', fmt(self._troubleshoot_time))
        # Auto stop reason (if available from auto_mode)
        self.timers_panel.update_time('auto_stop_reason', str(auto_stop_reason) if auto_stop_reason else '-')
        # Manual stop reason
        try:
            self.timers_panel.update_manual_stop_reason(str(manual_stop_reason) if manual_stop_reason else '-')
        except Exception:
            pass

        # Track and show elapsed time for stopped stages (auto/manual)
        # Initialize trackers if missing
        if not hasattr(self, '_auto_stage_current'):
            self._auto_stage_current = None
            self._auto_stage_started_at = None
        if not hasattr(self, '_manual_stage_current'):
            self._manual_stage_current = None
            self._manual_stage_started_at = None

        # Update auto stage tracker
        if self._auto_stage_current != auto_stopped_stage:
            self._auto_stage_current = auto_stopped_stage
            self._auto_stage_started_at = now if auto_stopped_stage and auto_stopped_stage != '-' else None
        auto_stage_elapsed = 0.0
        if self._auto_stage_started_at is not None:
            auto_stage_elapsed = max(0.0, now - self._auto_stage_started_at)
        auto_stage_label = '-' if not auto_stopped_stage else (
            auto_stopped_stage if auto_stopped_stage == '-' else f"{auto_stopped_stage} ({fmt(auto_stage_elapsed)})"
        )
        try:
            self.timers_panel.update_auto_stopped_stage(auto_stage_label)
        except Exception:
            pass

        # Update manual stage tracker
        if self._manual_stage_current != manual_stopped_stage:
            self._manual_stage_current = manual_stopped_stage
            self._manual_stage_started_at = now if manual_stopped_stage and manual_stopped_stage != '-' else None
        manual_stage_elapsed = 0.0
        if self._manual_stage_started_at is not None:
            manual_stage_elapsed = max(0.0, now - self._manual_stage_started_at)
        manual_stage_label = '-' if not manual_stopped_stage else (
            manual_stopped_stage if manual_stopped_stage == '-' else f"{manual_stopped_stage} ({fmt(manual_stage_elapsed)})"
        )
        try:
            self.timers_panel.update_manual_stopped_stage(manual_stage_label)
        except Exception:
            pass

    # --- New: bridge handlers for manual/auto step updates ---
    def _on_mode_step_changed(self, mode, step):
        try:
            if mode == 'auto':
                self.timers_panel.update_time('auto_current_step', str(step))
            else:
                self.timers_panel.update_time('manual_current_step', str(step))
        except Exception:
            pass

    def _on_mode_step_status(self, mode, key, ok, msg):
        try:
            # Derive a stop reason if failing
            if not ok:
                reason = f"{key}: {msg}" if msg else key
                if mode == 'auto':
                    # Debounce repeated identical reasons within a short window to avoid flicker
                    if getattr(self, '_last_auto_reason', None) != reason:
                        self._last_auto_reason = reason
                        self._last_auto_reason_time = time.time()
                        self._last_stopped_reason = reason
                        try:
                            self.timers_panel.update_time('auto_stop_reason', reason)
                        except Exception:
                            pass
                else:
                    if getattr(self, '_last_manual_reason', None) != reason:
                        self._last_manual_reason = reason
                        self._last_manual_reason_time = time.time()
                        try:
                            self.timers_panel.update_manual_stop_reason(reason)
                        except Exception:
                            pass
        except Exception:
            pass

    # Called when manual/auto cycle starts or stops; controls runtime accumulation
    def _on_mode_running_changed(self, mode, running):
        try:
            now = time.time()
            if not hasattr(self, '_run_clock'):
                self._run_clock = {'auto': None, 'manual': None}
            if running:
                # start clock if not already running
                if self._run_clock[mode] is None:
                    self._run_clock[mode] = now
            else:
                # stop clock and accumulate
                start = self._run_clock.get(mode)
                if start is not None:
                    dt = now - start
                    if mode == 'auto':
                        self._auto_mode_running_time += dt
                    else:
                        self._manual_mode_running_time += dt
                    self._run_clock[mode] = None
        except Exception:
            pass

    def on_camera_bypass_manual_changed(self, state):
        self.camera_bypass_manual = bool(state)

    def _handle_bypass_interlocks(self):
        main_win = self.window()
        current_user = getattr(main_win, 'current_user', None)
        is_admin = False
        if current_user:
            # If current_user is a dict or object
            if isinstance(current_user, dict):
                is_admin = current_user.get('role', '') == 'admin'
            else:
                is_admin = getattr(current_user, 'role', '') == 'admin'
        if not self.interlock_bypass_enabled:
            if is_admin:
                self.interlock_bypass_enabled = True
                self.bypass_interlocks_btn.setText("Disable Interlock Bypass")
                self.bypass_warning_label.setText("INTERLOCK BYPASS ACTIVE - UNSAFE!")
                self.bypass_warning_label.setStyleSheet('color: #fff; background: #c00; font-weight: bold; padding: 4px; border-radius: 4px;')
                self.append_status_log("[SECURITY] Interlock bypass enabled by admin.")
                self._audit_bypass_event("ENABLED")
                self.bypass_timer.start(self.bypass_timeout_seconds * 1000)
            else:
                QMessageBox.warning(self, "Access Denied", "Only admin users can enable interlock bypass.")
        else:
            self._disable_bypass()

    def _disable_bypass(self):
        self.interlock_bypass_enabled = False
        self.bypass_interlocks_btn.setText("Bypass Interlocks (Admin)")
        self.bypass_warning_label.setText("")
        self.append_status_log("[SECURITY] Interlock bypass disabled.")
        self._audit_bypass_event("DISABLED")
        self.bypass_timer.stop()

    def _auto_disable_bypass(self):
        if self.interlock_bypass_enabled:
            self._disable_bypass()
            QMessageBox.information(self, "Bypass Timeout", "Interlock bypass has been automatically disabled after timeout.")

    def _audit_bypass_event(self, action):
        user = getattr(self.parent(), 'current_user', {'username': 'unknown'})
        username = user['username'] if isinstance(user, dict) else getattr(user, 'username', 'unknown')
        timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        msg = f"{timestamp} | {username} | BYPASS {action}\n"
        log_path = os.path.join(os.getcwd(), 'bypass_audit.log')
        try:
            with open(log_path, 'a') as f:
                f.write(msg)
        except Exception as e:
            print(f"[AUDIT LOG ERROR] {e}")

    def on_user_logout(self):
        # Call this on logout/session change
        if self.interlock_bypass_enabled:
            self._disable_bypass()

    # def _handle_scan_vin(self):
    #     vin = self.vin_input.text().strip()
    #     # Reset all step statuses to pending
    #     for step in self.step_controls:
    #         self.step_controls[step]['status'].setPlainText('Pending')
    #         self.step_controls[step]['status'].setStyleSheet('color: orange; font-weight: bold;')
    #         self.step_controls[step]['button'].setEnabled(False)
    #     self.step_controls['Send']['button'].setEnabled(True)
    #     self.manual_stop_reason_label.setPlainText("")
    #     if not vin:
    #         self.step_controls['Send']['status'].setPlainText('No VIN')
    #         self.step_controls['Send']['status'].setStyleSheet('color: red; font-weight: bold;')
    #         self.manual_stop_reason_label.setPlainText('Stopped at: Send\nReason: No VIN entered')
    #         return
    #     # Animation: set Send to in progress
    #     self.step_controls['Send']['status'].setPlainText('In Progress...')
    #     self.step_controls['Send']['status'].setStyleSheet('color: blue; font-weight: bold;')
    #     try:
    #         conn_str = get_sqlserver_conn_str()
    #         import pyodbc
    #         conn = pyodbc.connect(conn_str, autocommit=True)
    #         c = conn.cursor()
    #         MES_TABLE = 'mes_data'  # Adjust if needed
    #         c.execute(f"SELECT * FROM {MES_TABLE} WHERE vin=? ORDER BY id DESC", (vin,))
    #         row = c.fetchone()
    #         if not row:
    #             self.step_controls['Send']['status'].setPlainText('VIN not found')
    #             self.step_controls['Send']['status'].setStyleSheet('color: red; font-weight: bold;')
    #             self.marking_string_display.setPlainText('')
    #             self.manual_stop_reason_label.setPlainText('Stopped at: Send\nReason: VIN not found in MES')
    #             conn.close()
    #             return
    #         # Get column names
    #         col_names = [desc[0] for desc in c.description]
    #         mes_row = dict(zip(col_names, row))
    #         model = mes_row.get('model_name', '').strip()
    #         try:
    #             with open('label_design_config.json', 'r') as f:
    #                 label_designs = json.load(f)
    #         except Exception:
    #             label_designs = []
    #         label_cfg = next((d for d in label_designs if d.get('label_name','').strip().lower() == model.lower()), None)
    #         if not label_cfg:
    #             self.step_controls['Send']['status'].setPlainText('No label design for model')
    #             self.step_controls['Send']['status'].setStyleSheet('color: red; font-weight: bold;')
    #             self.marking_string_display.setPlainText('')
    #             self.manual_stop_reason_label.setPlainText('Stopped at: Send\nReason: No label design for model')
    #             conn.close()
    #             return
    #         placeholders = label_cfg.get('placeholders', [])
    #         trimmed_fields = []
    #         for f in placeholders:
    #             val = mes_row.get(f['col_name'], '')
    #             if isinstance(val, str):
    #                 val = val[int(f['trim_start']):int(f['trim_end'])]
    #             trimmed_fields.append({'id': f.get('id', ''), 'value': val})
    #         job_number = str(label_cfg.get('job_number','')).zfill(4)
    #         job_str = f"WX,Job={job_number}"
    #         block_parts = []
    #         for pf in trimmed_fields:
    #             block_parts.append(f"BLK={pf['id']},CharacterString={pf['value']}")
    #         full_cmd = job_str + "," + ",".join(block_parts) + "\r"
    #         self.marking_string_display.setPlainText(full_cmd)  # Do not strip(), to preserve trailing \r
    #         self.step_controls['Send']['status'].setPlainText('OK')
    #         self.step_controls['Send']['status'].setStyleSheet('color: green; font-weight: bold;')
    #         if self.step_controls['Read']['auto'].isChecked():
    #             self._manual_marking_step_clicked('Read')
    #         else:
    #             self.step_controls['Read']['button'].setEnabled(True)
    #         conn.close()
    #     except Exception as e:
    #         self.step_controls['Send']['status'].setPlainText(f'Error: {e}')
    #         self.step_controls['Send']['status'].setStyleSheet('color: red; font-weight: bold;')
    #         self.marking_string_display.setPlainText('')
    #         self.manual_stop_reason_label.setPlainText(f'Stopped at: Send\nReason: {e}')

    def set_auto_mode_status_callback(self):
        # Connect auto mode status_callback to our handler for monitor tab animation
        if self.auto_mode:
            self.auto_mode.set_status_callback(self._auto_mode_status_handler)

    def _auto_mode_status_handler(self, message):
        # Parse message for step/stop reason and display in monitor tab with animation
        # If message contains '[AutoMode] ...', try to extract step and reason
        import re
        step = None
        reason = None
        # Example: '[AutoMode] Step: Marking', '[AutoMode] Stopped at: Compare, Reason: RX mismatch'
        m = re.search(r'Stopped at: ([^,]+), Reason: (.+)', message)
        if m:
            step = m.group(1).strip()
            reason = m.group(2).strip()
        elif 'Stopped at:' in message:
            parts = message.split('Stopped at:')
            if len(parts) > 1:
                step = parts[1].strip()
        elif 'Reason:' in message:
            parts = message.split('Reason:')
            if len(parts) > 1:
                reason = parts[1].strip()
        # Show in monitor tab with animation/format
        self.show_auto_mode_status(message, step, reason)

    # --- Manual Marking UI Control Handlers (stubs, to be filled with business logic) ---
    def handle_camera_program_change(self):
        """Handle camera program change for label present check."""
        print("[DEBUG] handle_camera_program_change called")
        self.camera_prog_status.setText('OK')

    def handle_label_check(self):
        """Handle label check command for camera."""
        print("[DEBUG] handle_label_check called")
        self.label_check_status.setText('OK')

    def handle_laser_error_reset(self):
        """Handle laser error reset via coil tag or command."""
        print("[DEBUG] handle_laser_error_reset called")
        self.laser_error_rect.setStyleSheet('background: #888; color: white; border-radius: 6px;')
        self.laser_error_rect.setText('Laser Error')

    def handle_marking_trigger(self):
        """Handle marking trigger via coil tag or string command."""
        print("[DEBUG] handle_marking_trigger called")
        try:
            if hasattr(self, 'marking_trigger_by_tag_checkbox') and self.marking_trigger_by_tag_checkbox.isChecked():
                laser_trigger_addr = self.get_address_by_description('LASER TRIGGER MARK', 110)
                print(f"[DEBUG] Laser Trigger: mark -> address {laser_trigger_addr}, value True")
                result = self.modbus_io.write_output(laser_trigger_addr, True) if self.modbus_io else None
                print(f"[DEBUG] Write result laser trigger: {result}")
                self.tag_manager.set_value(laser_trigger_addr, True)
            else:
                trigger_cmd = None
                # if label_cfg:
                #     trigger_cmd = label_cfg.get('trigger_cmd') or label_cfg.get('laser_trigger_cmd')
                if not trigger_cmd:
                    trigger_cmd = 'WX,StartMarking=1\r'  # Fallback default command
                print(f"[DEBUG] Sending laser trigger command: {trigger_cmd}")
                if self.laser_control:
                    self.laser_control.send_command(trigger_cmd)
                else:
                    print("[WARNING] laser_control is not available to send trigger command.")
        except Exception as e:
            print(f"[ERROR] Exception in handle_marking_trigger: {e}")

    def handle_servo_move(self):
        """Handle servo move as per label design JSON."""
        print("[DEBUG] handle_servo_move called")
        try:
            if hasattr(self, 'servo_control') and self.servo_control:
                # Move to a predefined position (e.g., 1000 units)
                self.servo_control.move_absolute(1000)
                self.append_status_log("Manual: SERVO MOVE to position 1000")
                self.servo_move_status.setText('OK')
                self.servo_position_label.setText('Pos: 1000')
            else:
                self.append_status_log("Manual: SERVO MOVE failed (no servo control available)")
                self.servo_move_status.setText('NG')
        except Exception as e:
            print(f"Error in servo move: {e}")
            self.append_status_log(f"Manual: SERVO MOVE failed: {str(e)}")
            self.servo_move_status.setText('NG')
    
    # def handle_servo_on(self, *args, **kwargs):
    #     print("[DEBUG] handle_servo_on called")
    #     """Turn the servo ON in manual mode."""
    #     try:
    #         if hasattr(self, 'servo_control') and self.servo_control:
    #             self.servo_control.servo_on(True)
    #             self.append_status_log("Manual: SERVO ON command sent")
    #         else:
    #             self.append_status_log("Manual: SERVO ON failed (no servo control available)")
    #     except Exception as e:
    #         print(f"Error in servo on: {e}")
    #         self.append_status_log(f"Manual: SERVO ON failed: {str(e)}")
    
    # def handle_servo_off(self, *args, **kwargs):
    #     print("[DEBUG] handle_servo_off called")
    #     """Turn the servo OFF in manual mode."""
    #     try:
    #         if hasattr(self, 'servo_control') and self.servo_control:
    #             self.servo_control.servo_on(False)
    #             self.append_status_log("Manual: SERVO OFF command sent")
    #         else:
    #             self.append_status_log("Manual: SERVO OFF failed (no servo control available)")
    #     except Exception as e:
    #         print(f"Error in servo off: {e}")
    #         self.append_status_log(f"Manual: SERVO OFF failed: {str(e)}")
    
    def handle_servo_reset(self, *args, **kwargs):
        print("[DEBUG] handle_servo_reset called")
        """Reset the servo error in manual mode."""
        try:
            if hasattr(self, 'servo_control') and self.servo_control:
                self.servo_control.reset_error()
                self.append_status_log("Manual: SERVO RESET command sent")
            else:
                self.append_status_log("Manual: SERVO RESET failed (no servo control available)")
        except Exception as e:
            print(f"Error in servo reset: {e}")
            self.append_status_log(f"Manual: SERVO RESET failed: {str(e)}")
    
    def handle_servo_home(self, *args, **kwargs):
        print("[DEBUG] handle_servo_home called")
        """Enhanced servo home with comprehensive error handling and status checks."""
        try:
            if not hasattr(self, 'servo_control') or not self.servo_control:
                self.append_status_log("Manual: SERVO HOME failed (no servo control available)")
                self._show_servo_popup("Servo Home Error", "No servo control available", "error")
                return
            
            # Check servo connection status
            servo_connected = False
            servo_on = False
            servo_ready = False
            manual_mode_addr = self.tag_manager.get_address_by_description('MANUAL', 16)
            auto_mode_addr = self.tag_manager.get_address_by_description('AUTO', 17)
            manual_mode_on = bool(self.tag_manager.get_value(manual_mode_addr))
            auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))
            if not manual_mode_on and  auto_mode_on:
                return


            #Suction
            CUTTER_REV_OUT_addr= self.get_address_by_description('CUTTER REV OUT',129)
            CUTTER_REV_OUT_addr_value = bool(self.tag_manager.get_value(CUTTER_REV_OUT_addr)) if CUTTER_REV_OUT_addr is not None else False
            CUTTER_DWN_OUT_addr= self.get_address_by_description('CUTTER FWD OUT',128)
            CUTTER_DWN_OUT_VALUE = bool(self.tag_manager.get_value(CUTTER_DWN_OUT_addr)) if CUTTER_DWN_OUT_addr is not None else False
            
                   
       
            if not CUTTER_REV_OUT_addr_value:
                 self.modbus_io.write_output(CUTTER_REV_OUT_addr, True)
                 self.tag_manager.set_value(CUTTER_REV_OUT_addr, True)
                 self.modbus_io.write_output(CUTTER_DWN_OUT_addr, False)
                 self.tag_manager.set_value(CUTTER_DWN_OUT_addr, False)

            # CUTTER_REV_OUT_addr= self.get_address_by_description('CUTTER REV OUT',129)

            # suction_1_output_addr = self.get_address_by_description('ID LABEL VACCUM SLV',133)

            
            # suction_1_input_address1 = self.get_address_by_description('SUCTION CYL 1 ON',35)
            # suction_1_input_value1 = bool(self.tag_manager.get_value(suction_1_input_address1)) if suction_1_input_address1 is not None else False

            # suction_2_input_address = self.get_address_by_description('SUCTION CYL 2 ON',36)
            # suction_2_input_value = bool(self.tag_manager.get_value(suction_2_input_address)) if suction_2_input_address is not None else False

            #Popup
            # stacker_pop_up_output_addr = self.get_address_by_description('STACKER POP UP OUT',130) 
            # stacker_pop_down_output_addr = self.get_address_by_description('STACKER POP DWN OUT',131)     

            # stacker_popup_input_up_address = self.get_address_by_description('ID LABEL STACKER STACKER UP',39)  
            # stacker_popup_input_down_address = self.get_address_by_description('ID LABEL STACKER STACKER DOWN',40)  

            # stacker_popup_input_up_value = bool(self.tag_manager.get_value(stacker_popup_input_up_address)) if stacker_popup_input_up_address is not None else False           

            # stacker_popup_input_down_value = bool(self.tag_manager.get_value(stacker_popup_input_down_address)) if stacker_popup_input_down_address is not None else False           

            id_label_popup_input_address1 = self.get_address_by_description('POPUP ON',42)
            id_label_holder_ouput_UP_addr1 = self.get_address_by_description('ID LABEL HOLDER UP',138)
            id_label_holder_ouput_DOWN_addr1 = self.get_address_by_description('ID LABEL HOLDER DOWN',139)
            id_label_popup_input_value1 = bool(self.tag_manager.get_value(id_label_popup_input_address1)) if id_label_popup_input_address1 is not None else False           
            
            if enabled:
                if suction_1_input_value1:
                     self.modbus_io.write_output(suction_1_output_addr1, True)
                     self.tag_manager.set_value(suction_1_output_addr1, True)  
                else:
                     self.modbus_io.write_output(suction_1_output_addr1, False)
                     self.tag_manager.set_value(suction_1_output_addr1, False)
                

            # # Get servo status from servo monitor tab if available
            # if hasattr(self, 'servo_monitor_tab') and self.servo_monitor_tab:
            #     servo_status = self.servo_monitor_tab.get_servo_status()
            #     if servo_status:
            #         servo_connected = servo_status.get('connected', False)
            #         servo_on = servo_status.get('servo_on', False)
            #         servo_ready = servo_status.get('state', 0) == 1
            
            # # If not connected, try to connect
            # if not servo_connected:
            #     try:
            #         # self.servo_control.connect()
            #         self.append_status_log("Manual: Attempting servo connection for home operation...")
            #         self._show_servo_popup("Servo Connection", "Connecting servo for home operation...", "warning")
                    
            #         # Wait a bit for connection
            #         QTimer.singleShot(2000, lambda: self._continue_servo_home())
            #         return
            #     except Exception as e:
            #         self.append_status_log(f"Manual: Servo connection failed - {str(e)}")
            #         self._show_servo_popup("Servo Connection Error", f"Failed to connect servo: {str(e)}", "error")
            #         return
            
            # # If connected but not ON, try to turn ON
            # if servo_connected and not servo_on:
            #     try:
            #         self.servo_control.servo_on()
            #         self.append_status_log("Manual: Turning servo ON for home operation...")
            #         self._show_servo_popup("Servo Power", "Turning servo ON for home operation...", "warning")
                    
            #         # Wait a bit for servo to turn on
            #         QTimer.singleShot(2000, lambda: self._continue_servo_home())
            #         return
            #     except Exception as e:
            #         self.append_status_log(f"Manual: Servo ON failed - {str(e)}")
            #         self._show_servo_popup("Servo Power Error", f"Failed to turn servo ON: {str(e)}", "error")
            #         return
            
            # # If ON but not ready, check for errors
            # if servo_on and not servo_ready:
            #     try:
            #         # Check for errors and clear them
            #         error_status = getattr(self.servo_control, 'get_error_status', lambda: False)()
            #         if error_status:
            #             # self.servo_control.clear_error()
            #             self.servo_control.reset_error()
            #             self.append_status_log("Manual: Cleared servo errors for home operation")
            #             self._show_servo_popup("Servo Error Cleared", "Servo errors cleared for home operation", "info")
                        
            #             # Wait a bit for reset
            #             QTimer.singleShot(2000, lambda: self._continue_servo_home())
            #             return
            #         else:
            #             self._show_servo_popup("Servo Not Ready", "Servo is ON but not ready for home operation", "warning")
            #             return
            #     except Exception as e:
            #         self.append_status_log(f"Manual: Error handling failed - {str(e)}")
            #         self._show_servo_popup("Servo Error Handling", f"Failed to handle servo errors: {str(e)}", "error")
            #         return
            
            # # Now proceed with home operation
            # self._continue_servo_home()
            
        except Exception as e:
            print(f"Error in servo home: {e}")
            self.append_status_log(f"Manual: SERVO HOME failed: {str(e)}")
            self._show_servo_popup("Servo Home Error", f"Servo home operation failed: {str(e)}", "error")
    
    def _continue_servo_home(self):
        """Continue servo home operation after connection/status checks"""
        try:
            # Check if servo is ready now
            servo_ready = False
            if hasattr(self, 'servo_monitor_tab') and self.servo_monitor_tab:
                servo_status = self.servo_monitor_tab.get_servo_status()
                if servo_status:
                    servo_ready = servo_status.get('state', 0) == 1
            
            if not servo_ready:
                self.append_status_log("Manual: Servo not ready for home operation")
                self._show_servo_popup("Servo Not Ready", "Servo is not ready for home operation", "warning")
                return
            
            # Execute home operation
            self.servo_control.home()
            self.append_status_log("Manual: SERVO HOME command sent successfully")
            self._show_servo_popup("Servo Home", "Servo home operation started", "info")
            
            # Monitor home completion
            QTimer.singleShot(1000, lambda: self._check_home_completion())
            
        except Exception as e:
            self.append_status_log(f"Manual: SERVO HOME execution failed - {str(e)}")
            self._show_servo_popup("Servo Home Error", f"Home operation failed: {str(e)}", "error")
    
    def _check_home_completion(self):
        """Check if servo home operation completed successfully"""
        try:
            if hasattr(self, 'servo_monitor_tab') and self.servo_monitor_tab:
                servo_status = self.servo_monitor_tab.get_servo_status()
                if servo_status:
                    position = servo_status.get('position', 0.0)
                    state = servo_status.get('state', 0)
                    
                    # Check if home position reached (position near 0)
                    if abs(position) < 0.1 and state == 1:
                        self.append_status_log("Manual: SERVO HOME completed successfully")
                        self._show_servo_popup("Servo Home Complete", f"Servo homed successfully at position {position:.2f}", "info")
                    else:
                        # Check again in 1 second
                        QTimer.singleShot(1000, lambda: self._check_home_completion())
        except Exception as e:
            self.append_status_log(f"Manual: Error checking home completion - {str(e)}")

    def handle_cutting(self):
        """Handle cutting via coil tag from tag manager."""
        print("[DEBUG] handle_cutting called")
        self.cutting_status.setText('OK')

    def handle_camera_post_mark(self):
        """Handle camera work after marking (post-mark check)."""
        print("[DEBUG] handle_camera_post_mark called")
        self.camera_post_status.setText('OK')

    # --- End of Manual Marking UI Control Handlers ---

    def _init_manual_marking_status_timer(self):
        """Start a timer to periodically update manual marking status rectangles."""
        self.manual_marking_status_timer = QTimer(self)
        self.manual_marking_status_timer.timeout.connect(self._update_manual_marking_status_rects)
        self.manual_marking_status_timer.start(500)  # Update every 500ms

    def _update_manual_marking_status_rects(self):
        """Update the status rectangles for TESA, Color Sensor, Laser Ready, and Laser Error."""
        # --- TESA Tape ---
        tesa_addr = None
        for tag in self.tag_manager.list_tags():
            if 'TESA' in str(tag.get('description', '')).upper():
                tesa_addr = tag['address']
                break
        tesa_val = self.tag_manager.get_value(tesa_addr) if tesa_addr is not None else None
        if tesa_val is True:
            self.tesa_status_rect.setStyleSheet('background: #0c0; color: white; border-radius: 6px;')
            self.tesa_status_rect.setText('TESA Tape: OK')
        elif tesa_val is False:
            self.tesa_status_rect.setStyleSheet('background: #c00; color: white; border-radius: 6px;')
            self.tesa_status_rect.setText('TESA Tape: NG')
        else:
            self.tesa_status_rect.setStyleSheet('background: #888; color: white; border-radius: 6px;')
            self.tesa_status_rect.setText('TESA Tape')

        # --- Color Sensor ---
        color_addr = None
        for tag in self.tag_manager.list_tags():
            if 'COLOR SENSOR' in str(tag.get('description', '')).upper():
                color_addr = tag['address']
                break
        color_val = self.tag_manager.get_value(color_addr) if color_addr is not None else None
        if color_val is True:
            self.color_sensor_status_rect.setStyleSheet('background: #0c0; color: white; border-radius: 6px;')
            self.color_sensor_status_rect.setText('Color Sensor: OK')
        elif color_val is False:
            self.color_sensor_status_rect.setStyleSheet('background: #c00; color: white; border-radius: 6px;')
            self.color_sensor_status_rect.setText('Color Sensor: NG')
        else:
            self.color_sensor_status_rect.setStyleSheet('background: #888; color: white; border-radius: 6px;')
            self.color_sensor_status_rect.setText('Color Sensor')

        # --- Laser Ready ---
        laser_ready_val = None
        if hasattr(self, 'laser_ready_by_tag_checkbox') and self.laser_ready_by_tag_checkbox.isChecked():
            laser_ready_addr = None
            for tag in self.tag_manager.list_tags():
                if 'LASER READY' in str(tag.get('description', '')).upper():
                    laser_ready_addr = tag['address']
                    break
            laser_ready_val = self.tag_manager.get_value(laser_ready_addr) if laser_ready_addr is not None else None
        elif hasattr(self, 'laser_ready_by_cmd_checkbox') and self.laser_ready_by_cmd_checkbox.isChecked():
            # Command-based check for Laser Ready
            try:
                if hasattr(self, 'laser_control') and self.laser_control:
                    success, ready_resp = self.laser_control._send_raw(b'RX,Ready\r')
                    if success and isinstance(ready_resp, (bytes, str)):
                        resp_text = ready_resp.decode(errors='ignore') if isinstance(ready_resp, bytes) else str(ready_resp)
                        if 'READY' in resp_text.upper():
                            laser_ready_val = True
                        else:
                            laser_ready_val = False
                    else:
                        laser_ready_val = None
                else:
                    laser_ready_val = None
            except Exception as e:
                laser_ready_val = None
        else:
            laser_ready_val = None
        if laser_ready_val is True:
            self.laser_ready_rect.setStyleSheet('background: #0c0; color: white; border-radius: 6px;')
            self.laser_ready_rect.setText('Laser Ready: OK')
        elif laser_ready_val is False:
            self.laser_ready_rect.setStyleSheet('background: #c00; color: white; border-radius: 6px;')
            self.laser_ready_rect.setText('Laser Ready: NG')
        else:
            self.laser_ready_rect.setStyleSheet('background: #888; color: white; border-radius: 6px;')
            self.laser_ready_rect.setText('Laser Ready')

        # --- Laser Error ---
        laser_error_val = None
        if hasattr(self, 'laser_error_by_tag_checkbox') and self.laser_error_by_tag_checkbox.isChecked():
            laser_error_addr = None
            for tag in self.tag_manager.list_tags():
                if 'LASER ERROR' in str(tag.get('description', '')).upper():
                    laser_error_addr = tag['address']
                    break
            laser_error_val = self.tag_manager.get_value(laser_error_addr) if laser_error_addr is not None else None
        elif hasattr(self, 'laser_error_by_cmd_checkbox') and self.laser_error_by_cmd_checkbox.isChecked():
            # Command-based check for Laser Error
            try:
                if hasattr(self, 'laser_control') and self.laser_control:
                    success, error_resp = self.laser_control._send_raw(b'RX,Error\r')
                    if success and isinstance(error_resp, (bytes, str)):
                        resp_text = error_resp.decode(errors='ignore') if isinstance(error_resp, bytes) else str(error_resp)
                        if 'ERROR' in resp_text.upper():
                            laser_error_val = True
                        else:
                            laser_error_val = False
                    else:
                        laser_error_val = None
                else:
                    laser_error_val = None
            except Exception as e:
                laser_error_val = None
        else:
            laser_error_val = None
        if laser_error_val is True:
            self.laser_error_rect.setStyleSheet('background: #c00; color: white; border-radius: 6px;')
            self.laser_error_rect.setText('Laser Error: NG')
        elif laser_error_val is False:
            self.laser_error_rect.setStyleSheet('background: #0c0; color: white; border-radius: 6px;')
            self.laser_error_rect.setText('Laser Error: OK')
        else:
            self.laser_error_rect.setStyleSheet('background: #888; color: white; border-radius: 6px;')
            self.laser_error_rect.setText('Laser Error')

        # (Add more status updates as needed)

    def _update_coil_btn_states(self):
        for addr, btn in self.coil_btns.items():
            state = bool(self.tag_manager.get_value(addr))
            btn.setChecked(state)
            if state:
                btn.setStyleSheet('background-color: #0c0; color: #fff; font-weight: bold;')
                btn.setText(f"{btn.text().split(':')[0]}: ON")
            else:
                btn.setStyleSheet('background-color: #888; color: #222; font-weight: bold;')
                btn.setText(f"{btn.text().split(':')[0]}: OFF")

    def _handle_fault_reset_all(self):
        # Reset all latched faults and update UI
        tags = self.tag_manager.list_tags()
        for tag in tags:
            desc = tag.get('description', '').upper()
            if tag.get('type') == 'coil' and any(key in desc for key in ['FAULT', 'EMERGENCY', 'ERROR']):
                self.tag_manager.set_value(tag['address'], False)
        self.append_status_log('All faults reset.')
        # Reset the manual marking live panel state so cycle resumes from pending
        if hasattr(self, 'manual_marking_live_panel'):
            self.manual_marking_live_panel.reset_fault()

    def _check_interlocks(self):
        # Returns True if any critical interlock is active
        interlock_tags = [
            self.tag_manager.get_address_by_description('CUTTER COVER SENSOR', 38),
            self.tag_manager.get_address_by_description('FUME EXTRACTOR READY', 45),
            self.tag_manager.get_address_by_description('SMOKE DETECTOR ALARM', 33),
            self.tag_manager.get_address_by_description('CONTROLLER AC FEEDBACK', 1),
        ]
        for addr in interlock_tags:
            if not self.tag_manager.get_value(addr):
                return True
        return False
    # def _latch_fault(self, reason):
    #     self._fault_latched = True
    #     self._fault_reason = reason
    #     self.emit_step_status("fault", False, reason)
    #     self.fault_blink_timer.start(500)  # Blink every 500ms
    def reset_fault(self):
        self._fault_latched = False
        self._pending_step = None
        # Use retentive_checkbox to determine mode
        if hasattr(self, 'retentive_checkbox') and self.retentive_checkbox.isChecked():
            # Retentive mode: resume from last step
            if hasattr(self, '_current_step'):
                self._current_step = self._current_step  # No-op, just for clarity
            else:
                self._current_step = 1
        else:
            # Restart from beginning
            self._current_step = 1
        self._update_live_status()
        self.append_status_log("FAULT LATCH CLEARED by operator.")
        self.fault_blink_timer.stop()
        if hasattr(self, 'fault_reset_btn'):
            self.fault_reset_btn.setText("Reset Fault")
            self.fault_reset_btn.setVisible(True)
            self.fault_reset_btn.setStyleSheet("background-color: orange; color: white; font-weight: bold; font-size: 14px; border-radius: 6px; padding: 6px 18px;")
        for key in getattr(self, 'status_labels', {}):
            self.emit_step_status(key, False, "")
        if hasattr(self, 'vin_input'):
            self.vin_input.setText("")

    def update_lvdt_status_label(self, ok):
        if ok:
            self.lvdt_status_label.setText("LVDT: OK")
            self.lvdt_status_label.setStyleSheet("font-size: 14px; font-weight: bold; color: green;")
        else:
            self.lvdt_status_label.setText("LVDT: Out of Range")
            self.lvdt_status_label.setStyleSheet("font-size: 14px; font-weight: bold; color: red;")

    # --- Fault Reset Button Blinking Timer (ADDED, non-intrusive) ---
    def _blink_fault_button(self):
        if not getattr(self, '_fault_latched', False):
            return
        if self._fault_blink_state:
            self.fault_reset_btn.setStyleSheet("background-color: red; color: white; font-weight: bold; font-size: 14px; border-radius: 6px; padding: 6px 18px;")
        else:
            self.fault_reset_btn.setStyleSheet("background-color: orange; color: white; font-weight: bold; font-size: 14px; border-radius: 6px; padding: 6px 18px;")
        self._fault_blink_state = not self._fault_blink_state
        # --- End Blinking logic ---

   
class VINMarkingLivePanel(QWidget):
    currentStepChanged = pyqtSignal(int)
    current_step_status_signal = pyqtSignal(str, bool, str)
    cycleRunningChanged = pyqtSignal(bool)
    vin_processed_signal = pyqtSignal(str, str)  # Signal for VIN processed with status
    def __init__(self, parent, tag_manager, laser_control, servo_control, camera_control, modbus_io=None, mes_client=None,modbus_poller=None):
        super().__init__(parent)
        self.parent_plant = parent
        self.tag_manager = tag_manager
        self.laser_control = laser_control
        self.servo_control = servo_control
        self.camera_control = camera_control
        self.modbus_io = modbus_io
        self.modbus_poller = modbus_poller
        self.mes_client = mes_client  # Store the MES client instance
        # Headless tower lamp controller using lamp_config.json
        # self._developer_tab = DeveloperBypassTab() 
        self.modbus_health = False
        
        try:
            self.tower_lamps = TowerLampControl(modbus_io=self.modbus_io, parent=self, allow_writes=True)
            # Set a safe default operation
            self.tower_lamps.current_operation = "STOP"
            self.tower_lamps.update_lamps()
        except Exception as e:
            # Fail-safe: if tower lamp widget cannot be created, continue without lamps
            self.tower_lamps = None
        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(8)
        # Track running state for manual panel as well
        self._was_running = False
        
        # Cycle timing variables
        self._cycle_start_time = None
        self._cycle_end_time = None
        self._last_cycle_time = 0  # in seconds (test value: 2:25)
        self._current_cycle_time = 0  # in seconds
        self.trim_line = None
        self.label_joint_check_count = 0 

        self.new_position = 0
        self.read_new_pos = False
        self.new_recon = False
        self.last_new_recon_value = False
        self.Last_new_recon2 = False
        self.last_read_pos = 0
        self.last_read_pos_done = False
        self.last_read_pos_for_rev = 0
        self.last_read_pos_done_for_rev = False
        self.store_reconnect_dev = False
        self.stop_signal_activate = False
        self.start_stop_color_update = False
        self.modbus_health = False
        self.servo_connecting = False

        self._marking_complete_signal_captured = False
        self._marking_complete_capture_time = None
        self._signal_capture_timer = QTimer()
        self._signal_capture_timer.timeout.connect(self._check_fast_signal_capture)
        self._signal_capture_timer.start(10)  # Check every 50ms for fast response
        
        # Initialize VIN_PROCESSED table
        self._init_vin_processed_table()
        self.mobus_health_timer = QTimer(self)
        # self.timer.timeout.connect(self._update_live_status)
        # self.mobus_health_timer.timeout.connect(self.update_compact_counts)
        self.mobus_health_timer.timeout.connect(self.modbus_health_update)  # Auto-refresh VIN counts
        self.mobus_health_timer.start(10)
        # Initialize checkbox states from external configuration (same as MES marking)
        self.checkbox_states = {
            'retentive_checkbox': True,
            'servo_bypass_check': False,
            'Camera_bypass_check': True,
            'label_present_bypass_check': False,
            'color_sensor_bypass_check': False,
            'job_bypass_check': False,
            'interlocks_bypass_check': True,
            'tesa_tape_bypass_check': False,
            'laser_ready_bypass_check': False,
            'laser_error_bypass_check': False,
            'servo_ready_bypass_check': False,
            'laser_marking_bypass_check': False,
            'door1_bypass_check': True,
            'door2_bypass_check': True,
            'door3_bypass_check': True,
            'lvdt_bypass_check': True,
            'latch_on_fault_checkbox': True,
            'fault_reset_auth_check': False
        }
        
        # Load checkbox states from JSON configuration file
        self._load_checkbox_config()
        
        # Create properties for backward compatibility with existing code
        self._create_checkbox_properties()
        
            # Add these timer variables at the class level (in __init__)
        self.home_timer = QTimer(self)
        self.home_timer.timeout.connect(self._on_home_timer_timeout)
        # self.home_timer.setSingleShot(True)  # Timer will only trigger once
        
        self.rev_move_timer = QTimer(self)
        self.rev_move_timer.timeout.connect(self._on_rev_move_timer_timeout)
        # self.rev_move_timer.setSingleShot(True)

             # In __init__ (add this with other timer declarations)
        self.step29_timer = QTimer(self)
        self.step29_timer.timeout.connect(self._on_step29_timer_timeout)
        # self.step29_timer.setSingleShot(True)

        self.step27_timer = QTimer(self)
        self.step27_timer.timeout.connect(self._on_step27_timer_timeout)
        self.take_trim_line = False
        
        # Air blower control
        self.airblower_timer = QTimer(self)
        self.airblower_timer.timeout.connect(self._deactivate_airblower)
        self.airblower_on = False
        self.airblower_coil_address = 91  # From tags.json (AIR BLOWER coil)
        self.airblower_control_timer = QTimer(self)
        self.airblower_control_timer.timeout.connect(self._check_airblower_control)
        self.airblower_control_timer.start(100)  # Check every 100ms
        
        # 3-second fault timers for air pressure, tesa tape, and emergency tags
        self.air_pressure_fault_timer = QTimer(self)
        self.air_pressure_fault_timer.timeout.connect(self._on_air_pressure_fault_timeout)
        self.air_pressure_fault_timer.setSingleShot(True)
        self.air_pressure_fault_start_time = None
        
        self.tesa_tape_fault_timer = QTimer(self)
        self.tesa_tape_fault_timer.timeout.connect(self._on_tesa_tape_fault_timeout)
        self.tesa_tape_fault_timer.setSingleShot(True)
        self.tesa_tape_fault_start_time = None
        
        self.emergency_fault_timer = QTimer(self)
        self.emergency_fault_timer.timeout.connect(self._on_emergency_fault_timeout)
        self.emergency_fault_timer.setSingleShot(True)
        self.emergency_fault_start_time = None

        self.emergency_fault_timer2 = QTimer(self)
        self.emergency_fault_timer2.timeout.connect(self._on_emergency_fault_timeout2)
        self.emergency_fault_timer2.setSingleShot(True)
        self.emergency_fault_start_time2 = None

        # Threading state variables for socket communication
        self._camera_thread = None
        self._laser_thread = None
        self._camera_worker = None
        self._laser_worker = None
        self._step_waiting_for_camera = None
        self._step_waiting_for_laser = None
        
        # --- Use existing centralized ServoStatusManager ---
        # The servo status manager is already initialized in PlantLayoutUIQt
        # We'll get access to it through the parent
        # Backoff flags to avoid UI freezes when VIN missing/not found
        self._wx_waiting_for_vin = False
        self._wx_retry_after_ms = 0
        self._wx_last_build_attempt_ms = 0
        try:
            if hasattr(self, 'vin_input') and self.vin_input is not None:
                self.vin_input.textChanged.connect(self._on_vin_text_changed_for_wx)
        except Exception:
            pass
        
        # --- Initialize counter_layout to fix UnboundLocalError ---
        counter_layout = QHBoxLayout()
        counter_layout.setContentsMargins(0,0,0,0)
        counter_layout.setSpacing(0)
        
        self.current_step_label = QLabel("Current Step: 1")
        self.current_step_label.setStyleSheet("color: #90ee90; font-weight: bold; font-size: 14px; background-color: #222; padding: 4px; border-radius: 4px;")
        self.fault_reset_layout = QVBoxLayout()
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
        
        self.fault_reset_layout.addWidget(self.fault_reset_btn, alignment=Qt.AlignRight)
        self.fault_reset_layout.addWidget(self.resume_option_dropdown)
        self.fault_reset_layout.addWidget(self.current_step_label)
        
        # Add cycle timer labels to the top
        timer_layout_widget = QWidget()
        timer_layout_widget.setStyleSheet("background-color:white")
        timer_layout = QHBoxLayout(timer_layout_widget)
        timer_layout.setContentsMargins(0,0,0,0)
        timer_layout.setSpacing(0)
        self.lblCurrentCycleTime = QLabel("Current: 00:00")
        self.lblCurrentCycleTime.setStyleSheet("font-weight:bold;color:#00ff00;background:#333;padding:4px;border-radius:4px; font-size:20px")
        self.lblLastCycleTime = QLabel("Last: 00:00")
        self.lblLastCycleTime.setStyleSheet("font-weight:bold;color:#ffaa00;background:#333;padding:4px;border-radius:4px;")
        timer_layout.addWidget(QLabel("Cycle Times: "))
        timer_layout.addWidget(self.lblCurrentCycleTime)
        timer_layout.addWidget(self.lblLastCycleTime)
        timer_layout.addStretch()
        
        self.layout.addWidget(timer_layout_widget)
        self.layout.addLayout(counter_layout)
        self.layout.addLayout(self.fault_reset_layout)
        # Connect signal to slot
        self.currentStepChanged.connect(self.update_current_step_label)
        self.current_step_status_signal.connect(self._set_status)
        self.vin_processed_signal.connect(self._on_vin_processed)

        # --- Add current step label ---
        
        self.current_step_label.setStyleSheet("color: #90ee90; font-weight: bold; font-size: 14px; background-color: #222; padding: 4px; border-radius: 4px;")
       
        # --- Add fault blink timer for fault latch UI feedback ---
        
        self.fault_blink_timer = QTimer(self)
        self.fault_blink_timer.timeout.connect(lambda: None)  # No-op or connect to a blink method if you want
        
        # --- Initialize bypass checkboxes for critical steps ---
        self.interlocks_bypass_enabled = True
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
        
        laser_mark_row = QVBoxLayout()
        cross_label = QLabel("Cross Command:")
        self.lblCurrentLine = QLabel("Current Line: -")
        self.cross_command_edit = QLineEdit()
        self.cross_command_edit.setPlaceholderText('Enter WX,CROSS... command')

        # laser_mark_cmd = QLabel("laser mark Command:")
        # self.laser_mark_cmd_edit = QLineEdit()
        # self.laser_mark_cmd_edit.setPlaceholderText('Enter WX,Start Mark... command')

        # self.step_reset_btn = QPushButton("Step Reset")
        # self.step_reset_btn.setStyleSheet("font-size: 14px; background: orange; color: white; font-weight: bold; border-radius: 6px; padding: 6px 18px;")
        # self.step_reset_btn.setVisible(True)  # Hide initially - only show when fault occurs
        # self.step_reset_btn.clicked.connect(self.on_step_reset_clicked)
        # laser_mark_row.addWidget(self.step_reset_btn, alignment=Qt.AlignRight)

        # laser_mark_row.addWidget(cross_label)
        laser_mark_row.addWidget(self.lblCurrentLine)
        # laser_mark_row.addWidget(self.cross_command_edit)

        # laser_mark_row.addWidget(laser_mark_cmd)
        # laser_mark_row.addWidget(self.laser_mark_cmd_edit)
        self.layout.addLayout(laser_mark_row)
        # Property for code access
        # self.cross_command = ''
        # # self.cross_command_edit.textChanged.connect(lambda text: setattr(self, 'cross_command', text))
        # self.laser_Mark_command = ''
        # self.laser_mark_cmd_edit.textChanged.connect(lambda text: setattr(self, 'laser_Mark_command', text))

        # Note: All checkbox UI elements have been moved to the separate Checkbox Configuration tab
        # Checkbox states are now managed via the checkbox_states dictionary and signals from that tab
        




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

        # --- Servo Position Input ---
        self.servo_pos_input = QLineEdit()
        self.servo_pos_input.setPlaceholderText('Servo Cut Position')
        self.layout.addWidget(self.servo_pos_input)

        # --- Cutting Counter UI ---
        self.cutting_count = 0
        self.total_count = 0
        self.fail_count = 0
        self.counter_layout = QHBoxLayout()
     

        # --- Timer for live monitoring ---
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_live_status)
        self.timer.start(500)
        self.servo_state_11_timer = QTimer(self)
        self.servo_state_11_timer.timeout.connect(self.servo_state_11_generator)
        # self.servo_state_11_timer.start(2000)
 
        # --- Separate timer for cycle timing (independent of main UI updates) ---
        self.cycle_timer = QTimer(self)
        self.cycle_timer.timeout.connect(self._update_cycle_timer_display)
        self.cycle_timer.start(1000)  # Update every 1 second for better performance

        self.buzzer_reset_timer = QTimer(self)
        self.buzzer_reset_timer.timeout.connect(self.buzzer_rst_input_chk)
        self.buzzer_reset_timer.start(100)

        self._reed_timer_for_bin = QTimer(self)
        self._reed_timer_for_bin.setInterval(5)
        self._reed_timer_for_bin.timeout.connect(self._reed_poll_for_bin)
        # self._reed_timer_for_bin.start()
    

        # --- Compact Label Counting UI (restored) ---
        self.compact_counting_basis = "collection_tray"
        self.compact_fail_detection_method = "laser_error"
        self.compact_total_count_val = 0
        self.compact_fail_count_val = 0
        self.compact_last_collection_tray_state = False
        self.compact_last_laser_marking_state = False
        self.compact_last_laser_complete_state = False
        counter_layout = QVBoxLayout()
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
        
        self.fault_reset_layout.addWidget(self.fault_reset_btn, alignment=Qt.AlignRight)
        self.fault_reset_layout.addWidget(self.resume_option_dropdown, alignment=Qt.AlignRight)

        self.layout.addLayout(counter_layout)
        self.layout.addLayout(self.fault_reset_layout)

        # --- Timer for live monitoring ---
        self.timer = QTimer(self)
        # self.timer.timeout.connect(self._update_live_status)
        self.timer.timeout.connect(self.update_compact_counts)
        self.timer.timeout.connect(self._refresh_vin_counts)  # Auto-refresh VIN counts
        self.timer.start(500)


        # --- Manual Mode Label ---
        manual_mode_label = QLabel("Manual Mode")
        manual_mode_label.setStyleSheet("font-size: 15px; font-weight: bold;")
        self.layout.addWidget(manual_mode_label)
        
        # Remove all other Fault Reset and Laser Error Reset button creations and connections in this panel
        # Remove: self.fault_reset_btn = QPushButton("Fault Reset (Admin/Engineer)")
        # Remove: self.fault_reset_btn = QPushButton("Fault Reset (Latch)")
        # Remove: self.laser_error_reset_btn = QPushButton(...)
        # Remove: self.laser_error_reset_btn.clicked.connect(...)
        # Remove: self.layout.addWidget(self.laser_error_reset_btn, ...)
        # Remove: self.layout.addRow('Laser Error Reset:', self.laser_error_reset_btn)
        
        # Initialize VIN counts
        self._refresh_vin_counts()
        # step reset 
        self._update_thread = None
        self._stop_thread = False
        self._update_interval = 100  # ms

        # self.start_live_updates()

    def _check_fast_signal_capture(self):
        """Fast polling (50ms) to capture marking complete signal immediately"""
        try:
            # Only check if we're in marking process and haven't captured the signal yet
            if (self.marking_running and not self._marking_complete_signal_captured and 
                hasattr(self, '_current_step') and self._current_step in [19, 191]):
                
                marking_done_addr = self.tag_manager.get_address_by_description('LASER MARKING COMPLETE', 70)
                if marking_done_addr:
                    current_marking_done = bool(self.tag_manager.get_value(marking_done_addr))
                    
                    if current_marking_done:
                        # Capture the signal immediately!
                        self._marking_complete_signal_captured = True
                        self._marking_complete_capture_time = time.time()
                        self.append_status_log("🚨 FAST CAPTURE: Laser marking complete signal detected and stored!")
        except Exception as e:
            # Silent fail - don't spam logs with errors
            pass
            
    def start_live_updates(self):
        """Start the live update thread"""
        if self._update_thread is None:
            self._stop_thread = False
            self._update_thread = threading.Thread(target=self._update_worker, daemon=True)
            self._update_thread.start()
            
    def stop_live_updates(self):
        """Stop the live update thread"""
        self._stop_thread = True
        if self._update_thread is not None:
            self._update_thread.join(timeout=1.0)
            self._update_thread = None
            
    def _update_worker(self):
        """Worker thread for live updates"""
        while not self._stop_thread:
            # Use QMetaObject.invokeMethod to run in main thread
            # self._update_live_status()
            QMetaObject.invokeMethod(self, "_update_live_status", Qt.QueuedConnection)
            time.sleep(self._update_interval / 1000.0)
            
    def closeEvent(self, event):
        """Ensure thread is stopped when window closes"""
        self.stop_live_updates()
        # Stop cycle timer
        if hasattr(self, 'cycle_timer') and self.cycle_timer.isActive():
            self.cycle_timer.stop()
        super().closeEvent(event)

    def servo_state_11_generator(self):
      try:
          if  self.servo_control.is_connected and not self.servo_control.is_servo_on and self.servo_control.current_state == 3:
              self.servo_control.reset_error()
              # self.servo_control.servo_on(True)
              # QTimer.singleShot(7000, self._attempt_servo_on_after_connect)

          if  self.servo_control.is_connected and not self.servo_control.is_servo_on and self.servo_control.current_state == 1 :
              # self.reset_error()
             self.servo_control.servo_on(True)
          print(f"current state in plant update live ===================/////======={self.servo_control.current_state} and state = {self.servo_control.new_state}")
          if self.servo_control.is_connected and  self.servo_control.is_servo_on and ((self.servo_control.new_state == 3 or self.servo_control.current_state == 3)or(self.servo_control.new_state == 0 or self.servo_control.current_state == 0)):
              print(f"trigger state 11 ===================/////======={self.servo_control.current_state} ")
              self.servo_control.reset_error()
              return
              
          if self.servo_control.new_state == 11 or self.servo_control.current_state == 11 :
              
              self.servo_control.reconnect_dev = True
              self.servo_control.wait_for_connect = False
              self.new_recon = True


          if self.servo_control.reconnect_dev != self.last_new_recon_value and self.servo_control.reconnect_dev == True:
             self.new_recon = True
             self.last_new_recon_value = self.new_recon
             print(f"self.self._new_recon  == {self.new_recon}  and self.store_reconnect_dev == {self.servo_reconect_signal_change}")
    


          return   
      except Exception as e:
            print(" Servo error authority failed == {e}")
            # Fail silently to avoid breaking the timer
            pass  




    def on_step_reset_clicked(self):
        # Reset cycle timing on reset (but don't update last cycle time)
        if self._cycle_start_time is not None:
            self._cycle_start_time = None
            self._current_cycle_time = 0
        
        self._current_step = 1
        # self._cycle_active = False
        self.vin_input.clear()
        self.currentStepChanged.emit(self._current_step)
        self._update_live_status()
    
    def _update_cycle_timer_display(self):
        """Update the cycle timer display in minutes:seconds format - runs independently"""
        try:
            # Safely get current step (default to 1 if not available)
            current_step = getattr(self, '_current_step', 1)
            
            # Update current cycle time if cycle is running (starts from step 5, after step 4 success)
            if hasattr(self, '_cycle_start_time') and self._cycle_start_time is not None and current_step >= 5:
                self._current_cycle_time = time.time() - self._cycle_start_time
            elif not hasattr(self, '_current_cycle_time'):
                self._current_cycle_time = 0
            
            # Safely get last cycle time
            if not hasattr(self, '_last_cycle_time'):
                self._last_cycle_time = 0
            
            # Format current cycle time
            current_minutes = int(self._current_cycle_time // 60)
            current_seconds = int(self._current_cycle_time % 60)
            current_time_str = f"Current: {current_minutes:02d}:{current_seconds:02d}"
            
            # Format last cycle time
            last_minutes = int(self._last_cycle_time // 60)
            last_seconds = int(self._last_cycle_time % 60)
            last_time_str = f"Last: {last_minutes:02d}:{last_seconds:02d}"
            
            # Update labels if they exist and are valid
            try:
                if hasattr(self, 'lblCurrentCycleTime') and self.lblCurrentCycleTime is not None:
                    self.lblCurrentCycleTime.setText(current_time_str)
            except:
                pass  # Label might be deleted or invalid
            
            try:
                if hasattr(self, 'lblLastCycleTime') and self.lblLastCycleTime is not None:
                    self.lblLastCycleTime.setText(last_time_str)
            except:
                pass  # Label might be deleted or invalid
                
        except Exception as e:
            # Fail silently to avoid breaking the timer
            pass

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
            
    # def _store_vin_to_processed_table(self, vin, ok_ng_status):
    #     """Store VIN data from MES_DATA to VIN_PROCESSED table with OK/NG status"""
    #     try:
    #         conn_str = get_sqlserver_conn_str()
    #         conn = pyodbc.connect(conn_str, autocommit=True)
    #         cursor = conn.cursor()
            
    #         # Get all rows from MES_DATA for this VIN
    #         cursor.execute("SELECT * FROM mes_data WHERE vin = ? ORDER BY id DESC", (vin,))
    #         rows = cursor.fetchall()
            
    #         if not rows:
    #             print(f"[WARNING] No MES_DATA found for VIN: {vin}")
    #             conn.close()
    #             return False
                
    #         # Get column names
    #         columns = [column[0] for column in cursor.description]
            
    #         # Insert each row into VIN_PROCESSED with OK/NG status
    #         for row in rows:
    #             # Create a dictionary of column names and values
    #             row_dict = dict(zip(columns, row))
                
    #             # Build INSERT statement
    #             columns_str = ', '.join(columns + ['ok_ng', 'processed_at'])
    #             placeholders = ', '.join(['?' for _ in columns] + ['?', '?'])
                
    #             # Prepare values
    #             values = list(row) + [ok_ng_status, datetime.datetime.now()]
    #             cursor.execute(f"set identity_insert VIN_PROCESSED ON")
    #             # Insert into VIN_PROCESSED
    #             cursor.execute(f"INSERT INTO VIN_PROCESSED ({columns_str}) VALUES ({placeholders})", values)
    #             cursor.execute(f"set identity_insert VIN_PROCESSED OFF")
    #         conn.close()
    #         print(f"[INFO] Stored VIN {vin} with status {ok_ng_status} to VIN_PROCESSED table")
            
    #         # Emit signal to update UI
    #         self.vin_processed_signal.emit(vin, ok_ng_status)
            
    #         return True
            
        # except Exception as e:
        #     print(f"[ERROR] Failed to store VIN to processed table: {e}")
        #     return False

    def _activate_airblower(self):
        try:
            # airblowe_input_addr = self.tag_manager.get_address_by_description('airblowe_input', 60)
                
            #     # Get value of address 61 (Roll Change FWD PB)
            # airblowe_input_value = bool(self.tag_manager.get_value(airblowe_input_addr))
            # if not airblowe_input_value:
            #     return
            """Turn on the air blower and set a timer to turn it off after 15 seconds."""
            # if not self.take_trim_line :
            #      try:
            #          self.take_trim_line = True
            #          wx_cmd, label_cfg, mes_row = self._build_wx_command(self.vin_memory)
            #      except Exception:
            #          mes_row = None
            #      if mes_row is None:
            #          return
            
            # self.trim_line = str(mes_row.get('trim_line', '')).strip().upper()
            # if  self.airblower_on and self.trim_line == '1':
            if  self.airblower_on:
                self.modbus_io.write_output(self.airblower_coil_address, True)
                self.tag_manager.set_value(self.airblower_coil_address, True)
                self.airblower_on = True
                # Set timer to turn off after 15 seconds (15000ms)
                self.airblower_timer.start(4000)
                print("Air blower activated for 15 seconds")
        except Exception as e:
            print(f"Error in _check_airblower_control: {e}")

    # def _deactivate_airblower(self):
    #     try:
           
    #         """Turn off the air blower and stop the timer."""
    #         if self.airblower_on:
    #             self.modbus_io.write_output(self.airblower_coil_address, False)
    #             self.tag_manager.set_value(self.airblower_coil_address, False)
    #             self.airblower_on = False
    #             print("Air blower deactivated")
    #         self.airblower_timer.stop()
    #         # self.take_trim_line = False
    #     except Exception as e:
    #         print(f"Error in _check_airblower_control: {e}") 

    def _deactivate_airblower(self):
      try:
          if not hasattr(self, '_deactivation_attempts'):
              self._deactivation_attempts = 0
              self._max_attempts = 10  # Maximum number of retry attempts
  
          if self._deactivation_attempts >= self._max_attempts:
              print("Max deactivation attempts reached. Giving up.")
              self._deactivation_attempts = 0
              self.airblower_timer.stop()
              return
  
          if self.airblower_on:
              # Send the command to turn off
              self.modbus_io.write_output(self.airblower_coil_address, False)
              self.tag_manager.set_value(self.airblower_coil_address, False)
              
              # Check if the command was successful
              is_off = not bool(self.tag_manager.get_value(self.airblower_coil_address))
              
              if is_off and self.last_modbus_health:
                  self.airblower_on = False
                  self._deactivation_attempts = 0
                  print("Air blower deactivated successfully")
                  self.airblower_timer.stop()
              else:
                  # If still on, schedule a retry
                  self._deactivation_attempts += 1
                  print(f"Air blower still on, retry attempt {self._deactivation_attempts}/{self._max_attempts}...")
                  self.airblower_timer.singleShot(1000, self._deactivate_airblower)
                  
      except Exception as e:
          print(f"Error in _deactivate_airblower: {e}")
          # If there's an error, retry after a delay
          if hasattr(self, '_deactivation_attempts'):
              self._deactivation_attempts += 1
          self.airblower_timer.singleShot(1000, self._deactivate_airblower) 

    def _check_airblower_control(self):
        """Check address 61 and control air blower based on its value."""
        try:
            scan_tag = self.tag_manager.get_address_by_description('SCANNER MODE',29)
            scan_trigger = bool(self.tag_manager.get_value(scan_tag))
            # self.emit_step_status("scan_trigger", scan_trigger, "")
            if not scan_trigger:
                return

            manual_mode_addr = self.tag_manager.get_address_by_description('MANUAL', 16)
            auto_mode_addr = self.tag_manager.get_address_by_description('AUTO', 17)
            manual_mode_on = bool(self.tag_manager.get_value(manual_mode_addr))
            auto_mode_on = bool(self.tag_manager.get_value(auto_mode_addr))

            if not  manual_mode_on and auto_mode_on:
                return
                        
            airblowe_input_addr = self.tag_manager.get_address_by_description('airblowe_input', 60)
            
            # Get value of address 61 (Roll Change FWD PB)
            airblowe_input_value = bool(self.tag_manager.get_value(airblowe_input_addr))
            
            if airblowe_input_value and not self.airblower_on:
                # Turn on air blower if address 61 is True and air blower is off
            #     self._activate_airblower()
                self.modbus_io.write_output(self.airblower_coil_address, True)
                self.tag_manager.set_value(self.airblower_coil_address, True)
                
            elif not airblowe_input_value and not self.airblower_on:
                # Turn off air blower if address 61 is False and air blower is on
                # self._deactivate_airblower()
                self.modbus_io.write_output(self.airblower_coil_address, False)
                self.tag_manager.set_value(self.airblower_coil_address, False)
                self.airblower_on = False
                print("Air blower deactivated")
                
        except Exception as e:
            print(f"Error in _check_airblower_control: {e}")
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
                insert_columns = [col for col in columns if col.lower() not in ['id', 'ok_ng','processed_at']]
                insert_values = [row[i] for i, col in enumerate(columns) if col.lower() not in ['id', 'ok_ng','processed_at']]
                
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
            # QMessageBox.information(self, "sql error vin proceed table", f"sql: {e}")
            print(f"[ERROR] Failed to store VIN to processed table: {e}")
            return False
          
    def _commit_pending_store_if_any(self):
        """Commit deferred OK/NG store for the current VIN, if pending. Mirrors MesMarking."""
        try:
            # QMessageBox.warning(self, "stroing data ", "stroing data ")
            status = getattr(self, '_pending_store_result', None)
            if not status:
                return False

            # Resolve VIN from panel inputs/state safely
            vin = None
            try:
                if hasattr(self, 'vin_memory') and isinstance(self.vin_memory, str) and self.vin_memory.strip():
                    vin = self.vin_memory.strip()
                elif hasattr(self, 'vin_input') and self.vin_input is not None:
                    txt = self.vin_input.text().strip()
                    vin = txt if txt else None
                if not vin and hasattr(self, 'current_vin_label'):
                    txt = self.current_vin_label.text().strip()
                    vin = txt if txt else None
            except Exception:
                pass

            if not vin:
                if hasattr(self, 'append_status_log'):
                    self.append_status_log("[WARN] No VIN available to commit pending store; will retry later")
                return False

            ok = self._store_vin_to_processed_table(vin, status)
            if ok:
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
        lbl = self.status_labels[key]
        lbl.setText(f"{lbl.text().split(':')[0]}: {icon} {msg}")
        lbl.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {'#0c0' if ok else '#c00'};")


        
    def update_current_step_label_2(self, reason, timestamp, step):
        try:
            # Update the UI
            self.current_step_label.setText(f"Current Step: {step}")
            
            # Log step movement to SQL event_log with timestamp
            log_event(
                'VinMarking', 
                'Alarm', 
                f'In step: {step}', 
                f' Alarm: {reason} at {timestamp}'
            )
        except Exception as e:
            import logging
            logging.error(f"Error in update_current_step_label: {e}")

    def _update_live_status(self):
  
        
        health = self.modbus_poller.get_polling_health()
        if health:
            self.modbus_health = health.get('ok')
            if not health.get('ok'):
                return

        # if self.modbus_health: 
      
           
                #    tag50 = self.tag_manager.get_address_by_description('DOOR LOCK 3',57)
                #    tag50_value = bool(self.tag_manager.get_value(tag50))
                   
                #    light_tag = self.tag_manager.get_address_by_description('MAINTANCE LIGHT',85)
                #    tag49 = self.tag_manager.get_address_by_description('DOOR LOCK 2',56)
                #    tag49_value= bool(self.tag_manager.get_value(tag49))

                #    if tag50_value == False or  tag49_value == False:
                                   
                #          self.modbus_io.write_output(light_tag, True)
                #          self.tag_manager.set_value(light_tag, True)
                #    else:
                #          self.modbus_io.write_output(light_tag, False)
                #          self.tag_manager.set_value(light_tag, False)
                        

                      
                        

        # Emit running state based on step index
        try:
            if not hasattr(self, '_current_step'):
                self._current_step = 1
            is_running_now = (self._current_step != 1) and (not getattr(self, '_fault_latched', False))
            if is_running_now != getattr(self, '_was_running', False):
                self._was_running = is_running_now
                self.cycleRunningChanged.emit(bool(is_running_now))
        except Exception:
            pass

        # Monitor FAULT RESET modbus input (address 22) for rising edge
        try:
            if not hasattr(self, '_prev_fault_reset'):
                self._prev_fault_reset = False
                
            fault_reset_tag = self.tag_manager.get_address_by_description('FAULT RESET', 22)
            fault_reset_now = bool(self.tag_manager.get_value(fault_reset_tag)) if fault_reset_tag is not None else False
            
            # Rising edge detection: OFF->ON transition triggers fault reset
            if fault_reset_now and not self._prev_fault_reset:
                self.on_fault_reset_clicked()  # Call existing fault reset function
                
            self._prev_fault_reset = fault_reset_now
        except Exception as e:
            pass
        # Emergency stop / latched fault => ERROR
        is_fault_latched = bool(getattr(self, '_fault_latched', False))
        emg_tag = self.tag_manager.get_address_by_description('PANEL EMERGENCY STOP', 109)
        is_emergency = bool(self.tag_manager.get_value(emg_tag)) if emg_tag is not None else Fal
        # if is_fault_latched or is_emergency:
        if is_fault_latched:
            self.tower_lamps.current_operation = "ERROR"
            self.tower_lamps.update_lamps()
            # Handle buzzer reset for both fault and stop buzzers
            self._handle_buzzer_reset()
            
            if is_fault_latched:
                return
        # # #Roll change Mode Active
        # tag57 = self.tag_manager.get_address_by_description('Roll Change active',57)
        # tag57_value = bool(self.tag_manager.get_value(tag57))
        # tag61 = self.tag_manager.get_address_by_description('Roll Change FWD',61) # fwd
        # tag61_value = bool(self.tag_manager.get_value(tag61))
        # tag62 = self.tag_manager.get_address_by_description('Roll Change REV',62) # Rev
        # tag62_value = bool(self.tag_manager.get_value(tag62))
        # if not hasattr(self, 'RollChangeHomeDone'):
        #     self.RollChangeHomeDone = False
        # try:    
        #          if not hasattr(self, '_prev_tag57'):
        #             self._prev_tag57 = False

        #          if tag57_value ==  True:   
        #              if  tag57_value != self._prev_tag57:
        #                  self.append_status_log(f"Roll Change active changed -> {tag57_value} (addr={tag57})")
        #                  self._prev_tag57 = tag57_value
        #                 #  self._latch_fault(f"ROLL CHANGE MODE IS ON:\n f{"Check input 57",tag57_value}")
        #                  self._show_servo_popup("ROLL CHANGE MODE", "Please change Mode OFF after Roll Change" , "Warnig")
                     
                        
        #              if not self.RollChangeHomeDone:
                        
        #                     try:
        #                         if self.servo_control:
        #                             self.servo_control.home()
        #                             QMessageBox.warning(self, "home done ", "home done")
        #                             self.RollChangeHomeDone = True
        #                     except Exception as e:
        #                         try:
        #                             self.append_status_log(f"Servo home skipped: {e}")
        #                         except Exception:
        #                          print(f"[WARN] Servo home skipped: {e}")
        #              if self.servo_control.get_position() == 0.00:     
        #                 self.RollChangeHomeDone = True
        #              if tag61_value :
        #                  self.servo_control.stop_jog()
        #                  self.servo_control.jog(1)
        #                  QMessageBox.warning(self, "servo forwarding", "servo forwarding has been activated")
        #              if tag62_value  :
        #                  self.servo_control.stop_jog()
        #                  self.servo_control.jog(0)
        #                  QMessageBox.warning(self, "servo reverse", "servo reverse has been activated")
        #              if not  tag61_value and not self.tag62_value:
        #                  self.servo_control.stop_jog()
                        
                         
        #          else :
        #              self.RollChangeHomeDone = False
        # except Exception as e:
        #     self.append_status_log(f"rol change mode movement: {e}")

        # --- Tower Lamp State Handling (early) ---
        # Map machine conditions to lamp operations defined in lamp_config.json
        try:

            scan_tag = self.tag_manager.get_address_by_description('SCANNER MODE',29)
            scan_trigger = bool(self.tag_manager.get_value(scan_tag))
            self.emit_step_status("scan_trigger", scan_trigger, "")
            if scan_trigger:
                print("lamp UPDATINGIN SCANNER MODE")
                if not hasattr(self, '_prev_stop_state'):
                    self._prev_stop_state = False

                if not hasattr(self, '_prev_auto_start'):
                    self._prev_auto_start = False

                if hasattr(self, 'tower_lamps') and self.tower_lamps is not None:
                    # Global guard to prevent conflicting updates from other modules
                    from lamp_setting import TowerLampControl as _TLC
                    if getattr(_TLC, '_global_update_in_progress', False):
                        return
                    setattr(_TLC, '_global_update_in_progress', True)
                    try:
                        # Emergency stop / latched fault => ERROR
                        is_fault_latched = bool(getattr(self, '_fault_latched', False))
                        emg_tag = self.tag_manager.get_address_by_description('PANEL EMERGENCY STOP', 109)
                        is_emergency = bool(self.tag_manager.get_value(emg_tag)) if emg_tag is not None else False
    
                        if is_fault_latched or is_emergency:
                            self.tower_lamps.current_operation = "ERROR"
                            self.tower_lamps.update_lamps()
                            # Handle buzzer reset for both fault and stop buzzers
                            self._handle_buzzer_reset()
                            
                            if is_fault_latched:
                                return
    
                        # Auto mode and power-up conditions
                        auto_mode_tag = self.tag_manager.get_address_by_description('AUTO')
                        auto_mode = bool(self.tag_manager.get_value(auto_mode_tag)) if auto_mode_tag is not None else False
    
                        # Power enable states (MS01..MS04)
                        ms01 = self.tag_manager.get_address_by_description('CONTROLLER AC MS01', 112)
                        ms02 = self.tag_manager.get_address_by_description('LASER HEAD AC MS02', 113)
                        # ms03 = self.tag_manager.get_address_by_description('FUME EXTRACTOR MS03', 82)
                        ms04 = self.tag_manager.get_address_by_description('SERVO ON MS04', 116)
                        ms01_v = bool(self.tag_manager.get_value(ms01)) if ms01 is not None else False
                        ms02_v = bool(self.tag_manager.get_value(ms02)) if ms02 is not None else False
                        # ms03_v = bool(self.tag_manager.get_value(ms03)) if ms03 is not None else False
                        ms04_v = bool(self.tag_manager.get_value(ms04)) if ms04 is not None else False
                        all_power_on = ms01_v and ms02_v and ms04_v
    
                          # AUTO START pulse -> latch AUTO RUN
                        auto_start_tag = self.tag_manager.get_address_by_description('AUTO START', 19)
                        auto_start_now = bool(self.tag_manager.get_value(auto_start_tag)) if auto_start_tag is not None else False
                        print(f"checking  lamps status curretn op in plant {self.tower_lamps.current_operation}  ")
                        # Rising-edge detect (pulse)
                        if auto_mode and all_power_on and (auto_start_now and not self._prev_auto_start):
                            self._auto_run_latched = True
    
                        if auto_start_now:
                            self.tower_lamps.current_operation = "AUTO RUN"
                            self.tower_lamps.update_lamps()
                        else :
                            self.tower_lamps.current_operation = "STOP"
                            self.tower_lamps.update_lamps()
                        # Clear latch on stop/fault/emergency
                        if not auto_start_now or is_fault_latched or not is_emergency:
                            self._auto_run_latched = False
                        
                        # Save for edge detection
                        self._prev_auto_start = auto_start_now
                        
                        # Priority-based lamp driving
                        if is_fault_latched or is_emergency:
                            self.tower_lamps.current_operation = "ERROR"
                            self.tower_lamps.update_lamps()
                            return
                        
                        else:
                            # Reset STOP state when in auto mode
                            if hasattr(self, '_prev_stop_state'):
                                self._prev_stop_state = False
                                
                            if not all_power_on and not auto_start_now:
                                self.tower_lamps.current_operation = "INITIALIZING"
                                self.tower_lamps.update_lamps()
                            else:
                                # Green stays on via latch until cleared by conditions above
                                self.tower_lamps.current_operation = "AUTO RUN" if self._auto_run_latched else "STOP"
                                self.tower_lamps.update_lamps()
                    finally:
                        setattr(_TLC, '_global_update_in_progress', False)
        except Exception as e:
            print(f"all lamp update errro in plant layout = {e}")
            # Do not break live loop due to lamp issues
            pass

        # Latch logic: if fault is latched, do not proceed
        if getattr(self, '_fault_latched', False):
            return

            
        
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
            
        # Initialize step tracking if not exists
        if not hasattr(self, '_current_step'):
            self._current_step = 1
            
        # Initialize fault monitoring with previous states for rising edge detection
        if not hasattr(self, '_fault_prev_states'):
            self._fault_prev_states = {}


        # Initialize fault timer tracking for 3-second delay mechanism
        if not hasattr(self, '_fault_timers'):
            self._fault_timers = {}  # Stores {fault_name: timestamp_when_fault_started}

        # Monitor all fault conditions with rising edge detection for buzzer
        self._monitor_fault_conditions()
            
        # Initialize VIN tracking for preventing re-marking
        if not hasattr(self, '_last_marked_vin'):
            self._last_marked_vin = None
            
        # Initialize marking completion tracking
        if not hasattr(self, '_marking_completed'):
            self._marking_completed = False
            
        # Always emit signal for current step at the start
        self.currentStepChanged.emit(self._current_step)
        
        # Note: Cycle timer display is now updated by separate timer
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
        if self.modbus_health: 
                tag80 = self.tag_manager.get_address_by_description('CONTROLLER AC MS01',112)
                tag80_value= bool(self.tag_manager.get_value(tag80))
                if not tag80_value:
                    self.modbus_io.write_output(tag80, True)
                    self.tag_manager.set_value(tag80, True)
                
                tag81 = self.tag_manager.get_address_by_description('LASER HEAD AC MS02',113)
                tag81_value= bool(self.tag_manager.get_value(tag81))
                if not tag81_value:
                   self.modbus_io.write_output(tag81, True)
                   self.tag_manager.set_value(tag81, True)
        
                tag82 = self.tag_manager.get_address_by_description('FUME EXTRACTOR MS03',114)
                tag82_value= bool(self.tag_manager.get_value(tag82))
                if not tag82_value:
                    self.modbus_io.write_output(tag82, True)
                    self.tag_manager.set_value(tag82, True)
        
                tag116 = self.tag_manager.get_address_by_description('SERVO ON MS04',116)
                tag116_value= bool(self.tag_manager.get_value(tag116))
                if not tag116_value:
                    self.modbus_io.write_output(tag116, True)
                    self.tag_manager.set_value(tag116, True)


                tag117 = self.tag_manager.get_address_by_description('SMC SERVO 2 MS05',117)
                tag117_value= bool(self.tag_manager.get_value(tag117))
                if not tag117_value:
                    self.modbus_io.write_output(tag117, True)
                    self.tag_manager.set_value(tag117, True)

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
                        #  self._fault_info(f"{"Door 2 bypass has been activated"}")
                        #  QMessageBox.warning(self, "Door2 Bypass", "Door 2 bypass has been activated")
                else:
                      if self._isDoor2Bypass:
                         self._isDoor2Bypass = False
                        #  QMessageBox.warning(self, "Door2 Bypass", "Door 2 bypass has been DE activated")   
        
                if getattr(self, 'door3_bypass_check_mode', False):
                      if not self._isDoor3Bypass:
                         self._isDoor3Bypass = True
                        #  self._fault_info(f"{"Door 3 bypass has been activated"}")
                        #  QMessageBox.warning(self, "Door3 Bypass", "Door 3 bypass has been activated")
                else:
                      if self._isDoor3Bypass:
                         self._isDoor3Bypass = False
                        #  QMessageBox.warning(self, "Door3 Bypass", "Door 3 bypass has been DE activated")   
        
        
                if getattr(self, 'lvdt_bypass_check_mode', False):
                      if not self._islvdtBypass:
                         self._islvdtBypass = True
                        #  self._fault_info(f"{"LVDT Sensor Bypass has been activated"}")
                        #  QMessageBox.warning(self, "lvdt Bypass", "lvdt bypass has been activated")
                else:
                      if self._islvdtBypass:
                         self._islvdtBypass = False
                        #  QMessageBox.warning(self, "lvdt Bypass", "lvdt bypass has been DE activated")   
        
                lvdt_ok = True
                if hasattr(self, 'lvdt_status_label'):  # Assume this is updated elsewhere
                    lvdt_ok = self.lvdt_status_label
               
                   
                        # self.emit_step_status("interlocks_ok", True, "Bypass active - interlocks skipped")
                if self.modbus_health: 

                   tag57_addr = self.tag_manager.get_address_by_description('Roll Change active',31)
                   tag57_value2 = bool(self.tag_manager.get_value(tag57_addr))
           
           
                   tag50 = self.tag_manager.get_address_by_description('DOOR LOCK 3',57)
                   tag50_value = bool(self.tag_manager.get_value(tag50))

                   

                   tag90 = self.tag_manager.get_address_by_description('CONTROLLER SHUTTER',125)
                   tag90_value = bool(self.tag_manager.get_value(tag90))
                #    if not tag90_value:
                #       self._latch_fault(f"Plant Layout : Laser Controller Shutter OFF Check Tag of CONTROLLER SHUTTER Address 91 Value = {tag90_value} ")  
                   tag49 = self.tag_manager.get_address_by_description('DOOR LOCK 2',56)
                   tag49_value= bool(self.tag_manager.get_value(tag49))


                   if tag57_value2:
                       self._latch_fault(f"ROLLER Change Mode:\n f{"ROLLER Change Mode ON"}")
                       self.modbus_io.write_output(tag90, False)
                       self.tag_manager.set_value(tag90, False)
           
                   elif( not lvdt_ok and not self._islvdtBypass ) and tag90_value and ( (not self._isDoor2Bypass and not tag49_value ) or (not self._isDoor3Bypass and  not tag50_value)):
                    #    self.modbus_io.write_output(tag90, False)
                    #    self.tag_manager.set_value(tag90, False)
           
                       if not lvdt_ok:
                          self._latch_fault(f"LVDT Fault:\n f{"Check LVDT movement"}")   
                       if not tag49_value and not self._isDoor2Bypass:
                          self._latch_fault(f"Door 2 open Fault:\n f{"DOOR 2 is Open in Scanner Mode, Value = ",tag49_value}")
                       if not tag50_value and not self._isDoor3Bypass:
                          self._latch_fault(f"Door 3 open Fault:\n f{"DOOR 3 is Open in Scanner Mode , Value =",tag50_value}")
                   else :
                       if not tag90_value:
                          self.modbus_io.write_output(tag90, True)
                       self.tag_manager.set_value(tag90, True)

        if self.modbus_health: #           Emergency Fault with 3-second timer
            tag78 = self.tag_manager.get_address_by_description('PANEL EMERGENCY STOP',109)
            tag78_value = bool(self.tag_manager.get_value(tag78))
            if tag78_value:
                if self.emergency_fault_start_time is None:
                    # Start 3-second timer for emergency fault
                    self.emergency_fault_start_time = time.time()
                    self.emergency_fault_timer.start(4000)  # 3 seconds
                # If timer is already running, do nothing until timeout
            else:
                # Fault cleared, stop timer if running
                if self.emergency_fault_timer.isActive():
                    self.emergency_fault_timer.stop()
                self.emergency_fault_start_time = None

        if self.modbus_health: #           Emergency Fault with 3-second timer
            tag77 = self.tag_manager.get_address_by_description('BE EMERGENCY STOP',107)
            tag77_value = bool(self.tag_manager.get_value(tag77))
            if tag77_value:
                if self.emergency_fault_start_time2 is None:
                    # Start 3-second timer for emergency fault
                    self.emergency_fault_start_time2 = time.time()
                    self.emergency_fault_timer2.start(10000)  # 3 seconds
                # If timer is already running, do nothing until timeout
            else:
                # Fault cleared, stop timer if running
                if self.emergency_fault_timer2.isActive():
                    self.emergency_fault_timer2.stop()
                self.emergency_fault_start_time2 = None

        if self.modbus_health:
                #           AIR PRESSURE FAULT with 3-second timer
            tag56 = self.tag_manager.get_address_by_description('AIR PRESSURE FAULT',76)
            tag56_value = bool(self.tag_manager.get_value(tag56))
            if not tag56_value:
                if self.air_pressure_fault_start_time is None:
                    # Start 3-second timer for air pressure fault
                    self.air_pressure_fault_start_time = time.time()
                    self.air_pressure_fault_timer.start(4000)  # 3 seconds
                # If timer is already running, do nothing until timeout
            else:
                # Fault cleared, stop timer if running
                if self.air_pressure_fault_timer.isActive():
                    self.air_pressure_fault_timer.stop()
                self.air_pressure_fault_start_time = None

        # Step 1: Check auto mode input tag
        if self._current_step == 1:
            auto_mode_tag = self.tag_manager.get_address_by_description('AUTO')
            auto_mode = bool(self.tag_manager.get_value(auto_mode_tag))
            self.emit_step_status("auto_mode", auto_mode, "")
            



            auto_start_lmp_tag = self.tag_manager.get_address_by_description('AUTO START LMP',98)
            self.modbus_io.write_output(auto_start_lmp_tag, False)
            self.tag_manager.set_value(auto_start_lmp_tag, False) 

            if not auto_mode:
                self._current_step = 1
                self.currentStepChanged.emit(self._current_step)
                return
                                # If compare failed, turn BIN2 ON as requested
            try:
               
               cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 128)
               cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
               cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 129)
               cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
               cutting_REED_DN = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 75)
               cutting_REED_DN_val= bool(self.tag_manager.get_value(cutting_REED_DN))
               if cutting_REED_DN_val or cutting_addr_fwd_val:
                       self.modbus_io.write_output(cutting_addr_fwd, False)
                       self.tag_manager.set_value(cutting_addr_fwd, False)
                       self.modbus_io.write_output(cutting_addr_rev, True)
                       self.tag_manager.set_value(cutting_addr_rev, True)

               self._reed_timer_for_bin.stop()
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
            self.emit_step_status("auto_start", auto_start, "")
            if not auto_start:
                self._current_step = 2
                self.currentStepChanged.emit(self._current_step)
                self.emit_step_status("auto_start", auto_start, "")
                return
            auto_start_lmp_tag = self.tag_manager.get_address_by_description('AUTO START LMP',98)
            self.modbus_io.write_output(auto_start_lmp_tag, True)
            self.tag_manager.set_value(auto_start_lmp_tag, True)
            self.emit_step_status("auto_start", auto_start, "auto start Done")
            self._current_step = 3
            self.currentStepChanged.emit(self._current_step)

        # Step 3: Check scan trigger
        if self._current_step == 3:
            scan_tag = self.tag_manager.get_address_by_description('SCANNER MODE')
            scan_trigger = bool(self.tag_manager.get_value(scan_tag))
            self.emit_step_status("scan_trigger", scan_trigger, "")
            if not scan_trigger:
                self._current_step = 3
                self.currentStepChanged.emit(self._current_step)
                return
            self._current_step = 4
            self.currentStepChanged.emit(self._current_step)
            fume_ext_addr = self.tag_manager.get_address_by_description('FUME EXTRACTOR START', 115)
            fume_ext_addr_value = bool(self.tag_manager.get_value(fume_ext_addr))
            # self.servo_control.home() 
            if not fume_ext_addr_value:
                self.modbus_io.write_output(fume_ext_addr, True)
                self.tag_manager.set_value(fume_ext_addr, True)
                self.emit_step_status("fume_ext_on", True, f"Fume extractor started step 4 (Address: {fume_ext_addr})")

        # Step 4: VIN present and validation
        if self._current_step == 4:
            # ✅ CHECK: If cross marking timer is still active, don't proceed - wait for cutting to complete
            if hasattr(self, 'marking_timer_for_cross') and self.marking_timer_for_cross.isActive():
                self.emit_step_status("vin_present", False, "Waiting for cross marking and cutting completion...")
                
                # Stop cycle timing when waiting for cross marking completion (but don't update last cycle time)
                if hasattr(self, '_cycle_start_time') and self._cycle_start_time is not None:
                    self._cycle_start_time = None
                    self._current_cycle_time = 0
                
                return  # Stay in step 4 until cross marking timer completes
            
            vin = self.vin_input.text().strip() if hasattr(self, 'vin_input') else None
            vin_present = bool(vin and vin.strip() != "")
            # Store the actual VIN string for later steps
            self.vin_memory = vin if vin_present else None
            # Check if VIN is empty
            if not vin_present:
                self.emit_step_status("vin_present", False, "VIN cannot be empty.")
                
                # Stop cycle timing when VIN validation fails (but don't update last cycle time)
                if hasattr(self, '_cycle_start_time') and self._cycle_start_time is not None:
                    self._cycle_start_time = None
                    self._current_cycle_time = 0
                
                self._latch_fault(f"VIN cannot be empty. Please Scan or Enter VIN")
                self._current_step = 1
                self.currentStepChanged.emit(self._current_step)
                return
                
            # Allow duplicate VINs - no restriction on re-marking
            # VIN validation only checks if VIN is present and not empty
                
            # VIN is valid and new - proceed
            self._last_marked_vin = vin.strip()
            self._marking_completed = False  # Reset marking completion flag
            self.emit_step_status("vin_present", True, f"VIN {vin.strip()} validated")
            
            # Start cycle timing when step 4 completes successfully
            self._cycle_start_time = time.time()
            self._current_cycle_time = 0
            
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
                        'TESA TAPE DETECTION SENSOR', 
                        'CUTTER COVER SENSOR', 
                        # 'HOME POSITION',
                        'LASER CONTROLLER ERROR',
                         'FUME EXTRACTOR ERROR', 
                         'CONTROLLER AC FEEDBACK',
                        'LASER HEAD AC FEEDBACK', 
                        'MODULAR IO POWER 24VDC',
                        #  'SURGE ARRESTER FEEDBACK',
                        # 'MES HIGH', 
                        # 'EMERGENCY 1', 
                        # 'EMERGENCY 2', 
                        'SMOKE DETECTOR ALARM'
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
                                'TESA TAPE DETECTION SENSOR': 36,
                                'CUTTER COVER SENSOR': 38,
                                # 'HOME POSITION': 18,
                                'LASER CONTROLLER ERROR': 43,
                                'FUME EXTRACTOR ERROR': 47,
                                'CONTROLLER AC FEEDBACK': 1,
                                'LASER HEAD AC FEEDBACK': 2,
                                'MODULAR IO POWER 24VDC': 10,
                                # 'SURGE ARRESTER FEEDBACK': 0,
                                # 'MES HIGH': 32,
                                # 'EMERGENCY 1': 27,
                                # 'EMERGENCY 2': 31,
                                'SMOKE DETECTOR ALARM': 33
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
                        # if interlock_name == "HOME POSITION PB LAMP" and not interlock_value:
                        #     failed_interlocks.append(f"{interlock_name} (Address: {addr})")                          
                        if interlock_name == "LASER CONTROLLER ERROR" and interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")          
                        if interlock_name == "FUME EXTRACTOR ERROR" and interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")                          
                        if interlock_name == "CONTROLLER AC FEEDBACK" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})") 
                        if interlock_name == "LASER HEAD AC FEEDBACK" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")          
                        if interlock_name == "MODULAR IO POWER 24VDC" and not interlock_value:
                            failed_interlocks.append(f"{interlock_name} (Address: {addr})")                          
                        # if interlock_name == "SURGE ARRESTER FEEDBACK" and not interlock_value:
                        #     failed_interlocks.append(f"{interlock_name} (Address: {addr})") 
                        # if interlock_name == "MES HIGH" and not interlock_value:
                        #     failed_interlocks.append(f"{interlock_name} (Address: {addr})")          
                        # if interlock_name == "EMERGENCY 1" and not interlock_value:
                        #     failed_interlocks.append(f"{interlock_name} (Address: {addr})")                          
                        # if interlock_name == "EMERGENCY 2" and not interlock_value:
                            # failed_interlocks.append(f"{interlock_name} (Address: {addr})") 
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
                # Clear any running timer if tesa tape is now OK
                if self.tesa_tape_fault_timer.isActive():
                    self.tesa_tape_fault_timer.stop()
                self.tesa_tape_fault_start_time = None
                self.emit_step_status("tesa_tape", True, f"TESA tape detected (Address: {tesa_addr})")
            else:
                # Start 3-second timer for tesa tape fault if not already started
                if self.tesa_tape_fault_start_time is None:
                    self.tesa_tape_fault_start_time = time.time()
                    self.tesa_tape_fault_timer.start(4000)  # 3 seconds
                    self.emit_step_status("tesa_tape", False, f"TESA tape not detected - waiting 3 seconds before fault (Address: {tesa_addr})")
                else:
                    # Timer is running, just update status
                    elapsed = time.time() - self.tesa_tape_fault_start_time
                    remaining = max(0, 3.0 - elapsed)
                    self.emit_step_status("tesa_tape", False, f"TESA tape not detected - fault in {remaining:.1f}s (Address: {tesa_addr})")
                
                # Don't proceed to next step while fault is pending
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
            
            tag43 = self.tag_manager.get_address_by_description('LASER TRIGGER READY',68)
            tag43_value = bool(self.tag_manager.get_value(tag43))
            
            if tag43_value:
                self.emit_step_status("laser_ready", True, f"Laser trigger ready (Address: {tag43})")
                self._current_step = 9
                self.currentStepChanged.emit(self._current_step)
                return
            else:
                self.emit_step_status("laser_ready", False, f"Laser trigger not ready (Address: {tag43})")
                self._latch_fault(f"Laser trigger not ready (Address: {tag43})")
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
                self._latch_fault(f"Laser in error (Address: {tag41})")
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
            
            try:
                # Check if servo ready bypass is enabled at START of step (same pattern as servo/camera bypass)
                if getattr(self, 'servo_ready_bypass_check_mode', False):
                    self.emit_step_status("servo_ready", True, "Bypass active - servo ready check skipped")
                    self._current_step = 11
                    self.currentStepChanged.emit(self._current_step)
                    return
                
                servo_ready = self._check_servo_ready()
                # servo_ready = self._check_servo_ready_with_popups()
                self.emit_step_status("servo_ready", servo_ready,"servo is ready")
                if not servo_ready: 
                    self._current_step = 10
                    # CRITICAL FAULT: Servo not ready - latch fault and stop processing
                    # self._latch_fault("Servo system not ready. Check servo connection and power.")
                    return
                self.servo_control.home() 
                self._current_step = 11
                self.currentStepChanged.emit(self._current_step)

            except Exception as e:

                print("servo check error step 10")  
                self.emit_step_status("servo_ready", False ,'servo check error step 10')
                return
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
                       self._latch_fault("VIN missing for WX build Check Data Present or not")
                       self._current_step = 11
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
                        self.wx_cmd, self.label_cfg, self.mes_row = self._build_wx_command(vin_for_wx)
                    finally:
                        # Restart MES client only if it was running before
                        if mes_client and was_running and hasattr(mes_client, 'start'):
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
        # Step 111: Camera Compare prog (with threading)
        if self._current_step == 111:
            if getattr(self, 'color_sensor_bypass_check_mode', False):
                # Camera bypass mode is active; skip camera program change
                self.emit_step_status("camera_compare", True, "Bypass active, camera compare skipped")
                self._current_step = 112
                self.currentStepChanged.emit(self._current_step)
            else:
                # Check if already waiting for camera worker
                if self._step_waiting_for_camera == 111:
                    return  # Already processing, wait for callback
                
                # Start camera worker thread for compare operation
                if self._start_camera_worker("_camera_compare"):
                    self._step_waiting_for_camera = 111
                    self.emit_step_status("camera_compare", True, "Camera compare in progress...")
                else:
                    self.emit_step_status("camera_compare", False, "Failed to start camera worker")
                    self._current_step = 111
                    self.currentStepChanged.emit(self._current_step)
 
        # Step 112: Camera TRG (with threading)
        if self._current_step == 112:
            if getattr(self, 'color_sensor_bypass_check_mode', False):
                # Camera bypass mode is active; skip camera program change
                self._set_status("camera_trg", True, "Bypass active, TRIGGER skipped")
                self._current_step = 12          
            else:
                # Check if already waiting for camera worker
                if self._step_waiting_for_camera == 112:
                    return  # Already processing, wait for callback
                
                # Start camera worker thread for trigger operation
                if self._start_camera_worker("_camera_trg"):
                    self._step_waiting_for_camera = 112
                    self.emit_step_status("camera_trg", True, "Camera trigger in progress...")
                else:
                    self.emit_step_status("camera_trg", False, "Failed to start camera worker")
                    self._current_step = 112
                    self.currentStepChanged.emit(self._current_step)
        

        if self._current_step == 113:
                
                if not self._servo_moving_for_joint :
                    self.airblower_on = True
                    self._activate_airblower() 
                    self._activate_servo_for_joint()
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
                    
                if not self._servo_read_pos_for_joint :
                       self._ReadPos_servo_for_joint()
                       self._current_step = 113
                       self.currentStepChanged.emit(self._current_step)
                       return     
                else:
                    self._current_step = 26
                    self.currentStepChanged.emit(self._current_step)  
                    return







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
            # Backoff if previous attempts recently failed/not found
            try:
                now_ms = int(time.time() * 1000)
                if getattr(self, '_wx_waiting_for_vin', False) and now_ms < getattr(self, '_wx_retry_after_ms', 0):
                    return
                # Throttle build attempts to at most once per 500ms
                if now_ms - getattr(self, '_wx_last_build_attempt_ms', 0) < 500:
                    return
                self._wx_last_build_attempt_ms = now_ms
            except Exception:
                pass
            try:
                  # Pause MES client during WX command building to prevent race conditions
                 mes_client = getattr(self, 'mes_client', None)
                 if mes_client and hasattr(mes_client, 'stop'):
                     mes_client.stop()
                 # Store results in instance variables for later use
                 self.wx_cmd, self.label_cfg, self.mes_row = self._build_wx_command(vin_for_wx)
                 self.wx_display.setPlainText(self.wx_cmd)
                 wx_built = bool(self.wx_cmd)
                 self.emit_step_status("wx_built", wx_built)
                 if not wx_built:
                     # Enter controlled wait instead of tight loop
                     try:
                         
                         self._wx_retry_after_ms = int(time.time() * 1000) + 1500  # 1.5s cooldown
                         self._wx_waiting_for_vin = True
                        #  self._wx_retry_after_ms = int(time.time() * 1000) + 1500  # 1.5s cooldown
                         self._current_step = 12
                         self.currentStepChanged.emit(self._current_step)
                         QTimer.singleShot(300, self._update_live_status)
                         return
                     except Exception:
                         self._current_step = 12
                         self.currentStepChanged.emit(self._current_step)
                         return
            finally:
                # Always restart MES client, even if there was an error
                if mes_client and hasattr(mes_client, 'start'):
                    mes_client.start()
            self._current_step = 13
            self.currentStepChanged.emit(self._current_step)

        # Step 13: Job Change (with threading)
        if self._current_step == 13:
            if getattr(self, 'job_bypass_check_mode', False):
                # Job bypass mode is active; skip job change
                self.emit_step_status("job_change", True, "Bypass active, job change skipped")
                
                self._current_step = 14
                self.currentStepChanged.emit(self._current_step)
            else:
                # Check if already waiting for laser worker
                if self._step_waiting_for_laser == 13:
                    return  # Already processing, wait for callback
                
                # Use stored values from instance variables
                if not hasattr(self, 'wx_cmd') or not hasattr(self, 'label_cfg') or not hasattr(self, 'mes_row'):
                    self.emit_step_status("job_change", False, "Missing WX command data")
                    self._current_step = 12  # Go back to step 12 to rebuild WX command
                    self.currentStepChanged.emit(self._current_step)
                    return
                
                # Extract job number from label_cfg
                job_number = self.label_cfg.get('job_number', '0001') if hasattr(self, 'label_cfg') else '0001'
                
                # Start laser worker thread for job change operation
                if self._start_laser_worker("_job_change", job_number=job_number):
                    self._step_waiting_for_laser = 13
                    self.memory_wx = self.wx_cmd  # Store WX command
                    self.emit_step_status("job_change", True, f"Job change to {job_number} in progress...")
                else:
                    self.emit_step_status("job_change", False, "Failed to start laser worker")
                    self._current_step = 13
                    self.currentStepChanged.emit(self._current_step)

        # Step 14: Camera Program Change (for label present)
        if self._current_step == 14:
            # self._handle_trim_line_bin_move()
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
                    prog_label_present = str(self.label_cfg.get('camera', {}).get('cam_prog_cmd_for_present', "999")) if self.label_cfg else "999"
                    # QMessageBox.information(self, "Camera Program Change", f"Changing camera program to: {prog_label_present}")
                    camera_prog_ok,prog_label_present = self._camera_program_change(prog_label_present)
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
                    self._latch_fault("Label Not Present. Label Not present.")
               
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

            fume_ext_addr = self.tag_manager.get_address_by_description('FUME EXTRACTOR START', 115)
            fume_ext_addr_value = bool(self.tag_manager.get_value(fume_ext_addr))
            if not fume_ext_addr_value:
                self.modbus_io.write_output(fume_ext_addr, True)
                self.tag_manager.set_value(fume_ext_addr, True)
                self.emit_step_status("fume_ext_on", True, f"Fume extractor started (Address: {fume_ext_addr})")
            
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
            if getattr(self, 'marking_running', False) == True:
                return
            tag43 = self.tag_manager.get_address_by_description('LASER TRIGGER READY',68)
            tag43_value = bool(self.tag_manager.get_value(tag43))
            
            if not tag43_value:
                self.emit_step_status("laser_ready", True, f"Laser trigger ready (Address: {tag43})")
                self._current_step = 19
                self.currentStepChanged.emit(self._current_step)
                return            
            # Initialize retry counter if not exists
            if not hasattr(self, 'laser_marking_retry_count'):
                self.laser_marking_retry_count = 0
                self.append_status_log(f"🔧 DEBUG: Initialized laser_marking_retry_count = 0")
            else:
                self.append_status_log(f"🔧 DEBUG: Current laser_marking_retry_count = {self.laser_marking_retry_count}")
            
            # Check if maximum retries exceeded
            if self.laser_marking_retry_count >= 3:  # Max 3 attempts
                error_msg = f"Laser marking failed after {self.laser_marking_retry_count} attempts"
                self.emit_step_status("laser_mark_trigger", False, error_msg)
                self._latch_fault(error_msg)
                self.laser_marking_retry_count = 0  # Reset for next cycle
                return

            mark_cmd = None            
            if getattr(self, 'laser_marking_bypass_check_mode', False):
                self.emit_step_status("laser_mark_trigger", True, "Bypass active - laser marking skipped")
                self._current_step = 20
                self.currentStepChanged.emit(self._current_step)
                return
            else:
                # Check if already waiting for laser worker
                if self._step_waiting_for_laser == 19:
                    return  # Already processing, wait for callback
                
                if self.laser_control:
                    if not mark_cmd:
                        mark_cmd = "WX,StartMarking=1\r"  # Fallback command
                    
                    # Start laser worker thread for marking operation
                    if self._start_laser_worker("_laser_start_marking", command=mark_cmd):
                        self._step_waiting_for_laser = 19
                        self.emit_step_status("laser_mark_trigger", True, f"Laser marking in progress...")
                        self.append_status_log(f"🔧 DEBUG: Started laser marking thread with retry_count = {self.laser_marking_retry_count}")
                    else:
                        self.emit_step_status("laser_mark_trigger", False, "Failed to start laser worker")
                        self._current_step = 19
                        self.currentStepChanged.emit(self._current_step)
                    return


        if self._current_step == 191:#
            # ✅ CHECK: If marking timer is still active, step 19 is still running - don't proceed
            if hasattr(self, 'marking_timer_for_ok') and self.marking_timer_for_ok.isActive():
                self.emit_step_status("laser_mark_trigger", True, "Waiting for marking completion from step 191...")
                return  # Stay in step 19 until marking timer completes
            self.marking_poll_count_for_ok = 0
            REGION_TIMES = {
                172: 360.0,
                756: 360.0,
                171: 410.0,
                175: 200.0,
                176: 200.0,
                163: 200.0,
                161: 410.0,
                167: 200.0,
                168: 200.0,
                169: 200.0,
                170: 200.0
            }            
        

          
            # Get region code with default to handle None case
            region_code = self.label_cfg.get('region_code')
            if region_code is not None:
                try:
                    region_code = int(region_code)  # Convert to integer
                    if region_code in REGION_TIMES:
                        required_time_mark = REGION_TIMES[region_code]
                    elif 161 < region_code < 171:
                        required_time_mark = 410
                    else:
                        required_time_mark = 410.0  # Default value
                except (ValueError, TypeError):
                    # Handle case where region_code can't be converted to int
                    required_time_mark = 410.0  # Default value
            else:
                required_time_mark = 410.0  # Default value if region_code is None          

            self.max_marking_polls_for_ok = required_time_mark # 45 seconds (100ms x 450)            
            self.max_marking_polls_for_ok = 450  # 45 seconds (100ms x 450)
            self._marking_ever_detected = False  # Reset marking detection flag
            # self._marking_done_callback_for_ok = self._after_marking_done_for_ok
            self.marking_timer_for_ok = QTimer(self)
            self.marking_timer_for_ok.timeout.connect(self._poll_marking_done_for_ok)
            self.marking_timer_for_ok.start(100)  # Poll every 100ms for 45 seconds total
            self.append_status_log("Laser marking started - waiting up to 45 seconds for completion detection with enhanced monitoring")    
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
                           self.emit_step_status("laser_mark_trigger", False, "Waiting for marking completion from step 19...")
                           self._current_step = 23 
                           return  # Stay in step 22 until marking timer completes
           

            if getattr(self, 'camera_bypass_check_mode', False):
                # Camera bypass mode is active; skip camera program change
                self.emit_step_status("camera_data_compare", True, "Bypass active, TRIGGER skipped")
                self._current_step = 23
                self.currentStepChanged.emit(self._current_step)
                self._handle_trim_line_bin_move()
            else:
                camera_data_ok, wx_cmd3, camera_data3 = self._compare_camera_data(self.memory_wx, self._camera_data2)
                self.emit_step_status("camera_data_compare", camera_data_ok,f"Camera Data Compare response:\nWX: {wx_cmd3}\nCamera: {camera_data3}")
                
                # --- New logic: If camera_data_ok is False, send WX,CROSS... and handle marking/cutting/stop ---
                if not camera_data_ok:
                    # If compare failed, turn BIN2 ON as requested
                    try:
                       from datetime import datetime
                       timestamp = datetime.now().strftime('%H:%M:%S')
                              
                       
                       self.update_current_step_label_2(
                           reason=f"Camera Data Compare response:\nWX: {wx_cmd3}\nCamera: {camera_data3}",
                           timestamp=timestamp,
                           step=self._current_step  # Fixed variable name
                       )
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
                        pass
                    try:
                       ocr_ok_addr = self.tag_manager.get_address_by_description('OCR SCAN OK', 102)
                       ocr_ok_val= bool(self.tag_manager.get_value(ocr_ok_addr))
                       ocr_not_ok_addr = self.tag_manager.get_address_by_description('OCR SCAN NOT OK', 106)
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
                                 # vin = self.vin_input.text().strip()
                        try:
                                  printing_ok_addr = self.tag_manager.get_address_by_description('PRINTING OK', 101)
                                  printing_ok_val= bool(self.tag_manager.get_value(printing_ok_addr))
                                  printing_not_ok_addr = self.tag_manager.get_address_by_description('PRINTING NOT OK', 105)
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
                               ocr_ok_addr = self.tag_manager.get_address_by_description('OCR SCAN OK', 102)
                               ocr_ok_val= bool(self.tag_manager.get_value(ocr_ok_addr))
                               ocr_not_ok_addr = self.tag_manager.get_address_by_description('OCR SCAN NOT OK', 106)
                               ocr_not_ok_val= bool(self.tag_manager.get_value(ocr_not_ok_addr))
                                  
                               if ocr_not_ok_val  :
                                     self.modbus_io.write_output(ocr_not_ok_addr, False)
                                     self.tag_manager.set_value(ocr_not_ok_addr, False)
                               if not ocr_ok_val:
                                      self.modbus_io.write_output(ocr_ok_addr, True)
                                      self.tag_manager.set_value(ocr_ok_addr, True)
                            except Exception:
                                self.emit_step_status("camera_data_compare", False, "Ocr not ok failed") 



                            # Execute trim-line based bin movement without blocking other steps
                            try:
                                self._handle_trim_line_bin_move()
                            except Exception as e:
                                print(f"BIn movement erro ==================================  {e}")
                            self.emit_step_status("mark_cross_command", True, "Cross Command Not Required")
                            self._current_step = 24
                                  # vin = self.vin_input.text().strip()
                            if self.vin_memory:
                               self._pending_store_result = "OK"
                  
                            self.currentStepChanged.emit(self._current_step)
                            

        if self._current_step == 23:
            if hasattr(self, 'marking_timer_for_cross') and self.marking_timer_for_cross.isActive():
                           self.emit_step_status("laser_mark_trigger", False, "Waiting for marking completion from step 19...")
                           self._current_step = 23 
                           return  # Stay in step 22 until marking timer completes
            
            self.marking_poll_count_for_cross = 0
            self.max_marking_polls_for_cross = 10  # 10 seconds (500ms x 20)
            self._marking_done_callback_for_cross = self._after_marking_done_for_cross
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
                     self._handle_trim_line_bin_move()                   
            fume_ext_addr = self.tag_manager.get_address_by_description('FUME EXTRACTOR START', 115)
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
                    self.airblower_on = True
                    self._activate_airblower()  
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
                elif self._servo_read_pos and self._servo_moving:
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
                    self.last_new_recon_value  = False
                    self.Last_new_recon2  = False
                    self.last_read_pos_done = False
                    self._current_step = 27
                    self.currentStepChanged.emit(self._current_step)
                    return
            # else:
            #     self._current_step = 27
            #     self.currentStepChanged.emit(self._current_step)
            #     return

        if self._current_step == 27:      
            if hasattr(self, 'step27_timer') and self.step27_timer.isActive():
                #    self.emit_step_status("laser_mark_trigger", False, "Waiting for marking completion from step 19...")
                #    self._current_step = 23 
               return
            self.step27_timer_count = 0
            self.max_step27_timer= 4 
            self.step27_timer.start(100)                     
            cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 128)
            cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
            cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 129)
            cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
            cutting_REED_up = self.tag_manager.get_address_by_description('CUTTER UP REED SW', 74)
            cutting_REED_up_val= bool(self.tag_manager.get_value(cutting_REED_up))
            print(f"Fwd{cutting_addr_fwd_val},rev{cutting_addr_fwd_val}")

            if cutting_REED_up_val == True or cutting_addr_fwd_val == False:
                    print(f"Fwwwwd{cutting_addr_fwd_val},reeeev{cutting_addr_fwd_val}")
                    self.modbus_io.write_output(cutting_addr_fwd, True)
                    self.tag_manager.set_value(cutting_addr_fwd, True)
                    self.modbus_io.write_output(cutting_addr_rev, False)
                    self.tag_manager.set_value(cutting_addr_rev, False)
                    print(f"Fwwwwd{cutting_addr_fwd_val},reeeev{cutting_addr_fwd_val}")
                    self.emit_step_status("cutting", True, "Cutting done")
                    self._current_step = 28
                    # self.airblower_on = True
                    # self._activate_airblower() 
                    
                    return
            else :
                self._current_step = 27
                self.currentStepChanged.emit(self._current_step) 
                return 

        if self._current_step == 28:
            if hasattr(self, 'step27_timer') and self.step27_timer.isActive():
                #    self.emit_step_status("laser_mark_trigger", False, "Waiting for marking completion from step 19...")
                #    self._current_step = 23
               return
            cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 128)
            cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
            cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 129)
            cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
            cutting_REED_DN = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 75)
            cutting_REED_DN_val= bool(self.tag_manager.get_value(cutting_REED_DN))
            if cutting_REED_DN_val or  cutting_addr_rev_val == False:
                    self.modbus_io.write_output(cutting_addr_fwd, False)
                    self.tag_manager.set_value(cutting_addr_fwd, False)
                    self.modbus_io.write_output(cutting_addr_rev, True)
                    self.tag_manager.set_value(cutting_addr_rev, True)
                    self.emit_step_status("cutting", True, "Cutting done")
                    # self.airblower_on = True
                    # self._activate_airblower() 
                    self._current_step = 29
                    self.currentStepChanged.emit(self._current_step) 
                    return
                   
            else:
                if not cutting_REED_DN_val and  not cutting_addr_fwd_val :
                   self._current_step = 27
                   self.currentStepChanged.emit(self._current_step)
                   return
        if self._current_step == 29: 
            if hasattr(self, 'step29_timer') and self.step29_timer.isActive():
                #    self.emit_step_status("laser_mark_trigger", False, "Waiting for marking completion from step 19...")
                #    self._current_step = 23 
               return
            self.step29_timer_count = 0
            self.max_step29_timer= 4 
            self.step29_timer.start(100)  # Stay in step 22 until marking timer completes
            cutting_REED_up = self.tag_manager.get_address_by_description('CUTTER UP REED SW', 74)
            cutting_REED_up_val= bool(self.tag_manager.get_value(cutting_REED_up))
            if cutting_REED_up_val:
                    # self.airblower_on = True
                    # self._activate_airblower() 
                    self._current_step = 30
                    self.currentStepChanged.emit(self._current_step) 
                    return
                   
            else:           
                    cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 128)
                    cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
                    cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 129)
                    cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
                    cutting_REED_DN = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 75)
                    cutting_REED_DN_val= bool(self.tag_manager.get_value(cutting_REED_DN))
                    if cutting_REED_DN_val or  cutting_addr_rev_val == False:
                            self.modbus_io.write_output(cutting_addr_fwd, False)
                            self.tag_manager.set_value(cutting_addr_fwd, False)
                            self.modbus_io.write_output(cutting_addr_rev, True)
                            self.tag_manager.set_value(cutting_addr_rev, True)
                            self.emit_step_status("cutting", True, "Cutting done")
        
                            self._current_step = 29
                            self.currentStepChanged.emit(self._current_step) 
                            return
                    return






        if self._current_step == 30:   
          try:            
             if not hasattr(self, 'RollChangeHomeDone2'):
                self.RollChangeHomeDone2 = False

             if not self.RollChangeHomeDone2:
                  if self.servo_control.is_servo_on and self.servo_control.is_connected:
                     self.servo_control.home() 
                  else:
                      return
                  self._start_home_timer()
                  self.RollChangeHomeDone2 = True

             if hasattr(self, 'home_timer') and self.home_timer.isActive():
                        
                        #    self.emit_step_status("laser_mark_trigger", False, "Waiting for marking completion from step 19...")
                        #    self._current_step = 23 
                           return  # Stay in step 22 until marking timer completes
             if self.servo_control.is_connected and self.servo_control.is_servo_on:  
                # if self.servco_control.current_state == 1 :
                   if self.servo_control.get_position() == 0.0:     
                        self.RollChangeHomeDone2 = True
                        self._current_step = 301
                        self.currentStepChanged.emit(self._current_step)
                   else:
                        self.RollChangeHomeDone2 = False
                        self._current_step = 30
                        self.currentStepChanged.emit(self._current_step)
                        return
          except Exception as e:
             self.emit_step_status("servo_move", False, f"Unexpected error: {str(e)}")
             self._current_step = 30
             self.currentStepChanged.emit(self._current_step)
             return

        if self._current_step == 301:
          try:
             if not hasattr(self, 'reverse_moving'):
                self.reverse_moving = False



             if hasattr(self, 'rev_move_timer') and self.rev_move_timer.isActive():
                        #  cur_pos1 = self.servo_control.get_position()
                        #  if  cur_pos1 < 0:
                        #       self.reverse_moving = True
                        #  else:
                        #       self.reverse_moving = False
                        #    self.emit_step_status("laser_mark_trigger", False, "Waiting for marking completion from step 19...")
                        #    self._current_step = 23 
                         return  # Stay in step 22 until marking timer completes
             if  hasattr(self, 'rev_move_timer') and  not self.rev_move_timer.isActive():
                         cur_pos2 = self.servo_control.get_position()
                         if  cur_pos2 > -100 and cur_pos2 < 0 :
                              self.reverse_moving = False

             if self.servo_control.get_position() <= -100:
                    #   self.last_read_pos4 = 0
                    #   self.last_read_pos_done4 = False
                      self.reverse_moving = True
             else:
                    self.reverse_moving = False

                           


             if not self.reverse_moving:
                 try:
                    #  self._refresh_all_tables()
                    #  self._refresh_mesh_and_repint_tables()
                     if self._cycle_start_time is not None:
                        self._cycle_end_time = time.time()
                        self._last_cycle_time = self._current_cycle_time
                        # self._last_cycle_time = self._current_cycle_time
                        # self._last_cycle_time = self._cycle_end_time - self._cycle_start_time
                        self._cycle_start_time = None
                        self._current_cycle_time = 0
                        
                     # Check servo state before moving
                     if not self.servo_control.is_servo_on:
                         self.emit_step_status("servo_move", False, "Servo is not ON")
                         return
                     if self.servo_control.is_servo_on and self.servo_control.is_connected:
                        state = self.servo_control.get_state()
                     if state not in [1]:  # Only allow move if in Ready (1) or Disabled (0) state
                         self.emit_step_status("servo_move", False, f"Invalid servo state: {state})")
                         return
             
                     if self.servo_control.is_servo_on and self.servo_control.is_connected:# Attempt to move
                         servo_state = self.servo_control.get_state()
                         if  not servo_state == 5:
                             self.servo_control.move_absolute(-100)
                             self.emit_step_status("servo_move", False, f"MOVING REVERSE -100: ")
                        
                         cur_pos3 = self.servo_control.get_position()
                         if  cur_pos3 < 0 :
                              self.reverse_moving = True
                              self.emit_step_status("servo_move", False, f"reverse_moving = TRUE in condition:if  cur_pos3 < 0 : ")
                         else:
                              self.reverse_moving = False
                              self.emit_step_status("servo_move", False, f"reverse_moving = TRUE in else  condition of :if  cur_pos3 < 0 : ")
                             
                     else:
                         return  

                    #  self.on_step_reset_clicked()
                     self.vin_input.clear()
                    #  self._cycle_active = False
                    #  self._maybe_start_cycle()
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
                     self.emit_step_status("servo_move", False, f"Unexpected error step 30: {str(e)}")
                     self._latch_fault(f"Unexpected error during servo move: {str(e)}")
                     return
             if self.servo_control.is_servo_on and self.servo_control.is_connected:

            #    if cur_pos > 0 and self.last_read_pos_done_for_rev == False:
            #        self.last_read_pos_for_rev = cur_pos
            #        self.last_read_pos_done_for_rev = True
            
            #    if cur_pos == self.last_read_pos:
            #        self._servo_moving_for_joint = False
            #        return   

                   
    

            #    if cur_pos4 >= float(pos):
            #        self.emit_step_status("position_verification", True, f"Position verified: {pos}")
            #        print(f"Position verified: {pos}")
            #        self._servo_read_pos = True
            #                return
               if self.servo_control.get_position() <= -100:
                      self.last_read_pos4 = 0
                      self.last_read_pos_done4 = False
                      self.reverse_moving = True
                      self.RollChangeHomeDone2 = False
                      self.servo_control.home() 
                      
                      self.emit_step_status("servo_move", False, f"reverse move done in condition:  if self.servo_control.get_position() <= -100 ")
  
                      # for key,lbl in self.status_labels.items():
                      #     lbl.setText(f"{lbl.text().split(':')[0]}:")
                      #     lbl.setStyleSheet("font-size: 13px; font-weight: bold; color: black;")
                          # New: clear cycle state after 26–30 completes
                    #   self._cycle_active = False
                    #   self._cycle_ready_for_26_30 = False
                    #   self._cycle_source = None
                    #   self._cycle_queue = []
                    #   self._current_cycle_index = 0
                      # Commit any deferred OK/NG store at cycle end
                      if hasattr(self, '_commit_pending_store_if_any'):
                          self._commit_pending_store_if_any()
                      # End cycle timing when transitioning from step 30 to step 1
  
                      
                      # Marking cycle completed - start non-blocking label detection check
                    #   self._start_label_detection_check(self.vin_memory)
                      # self._set_current_vin_from_cycle()
                     
                      self._current_step = 1
                      self.currentStepChanged.emit(self._current_step)
                      return
               else:
                    cur_pos4 = self.servo_control.get_position()
                    if cur_pos4 == self.last_read_pos4 and  cur_pos4 > -100:
                               self.reverse_moving = False
                               
                               self.emit_step_status("servo_move", True, f"stuck in CONDITION  if cur_pos4 == self.last_read_pos4 and  cur_pos4 > -100 : : {cur_pos4}")
                               print(f"stuck in position : {cur_pos4}")
                               return      
                            
                    if cur_pos4 < 0 and  cur_pos4 > -100 and cur_pos4 != self.last_read_pos4:
                       self.last_read_pos4 = cur_pos4
                       self.last_read_pos_done4 = True
                       self.reverse_moving = False
                       self.emit_step_status("position_verification", True, f"last position reading IN if cur_pos4 < 0 and  cur_pos4 > -100 and cur_pos4 != self.last_read_pos4:: {self.last_read_pos4}")
                       print(f"last position reading: {self.last_read_pos4}")
                       return
                    self.reverse_moving = False
                    self._current_step = 301
                    self.currentStepChanged.emit(self._current_step)
                    return  
             else:
                self._current_step = 301
                self.reverse_moving = False
                self.currentStepChanged.emit(self._current_step)
                return             
          except Exception as e:
             self.emit_step_status("servo_move", False, f"Unexpected error: {str(e)}")
             self._current_step = 301
             self.currentStepChanged.emit(self._current_step)
             return


             
    
        if self._current_step == 31:
            if hasattr(self, 'step31_timer') and self.step31_timer.isActive():
                return  # Stay in step 30 until timer completes
            self.step31_timer_count = 0
            self.max_step31_timer= 4 
            self.step31_timer.start(1000)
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
    

    
    # Add these timer callback methods
    def _on_home_timer_timeout(self):
        if self.servo_control.is_connected and self.servo_control.is_servo_on:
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
            # self._latch_fault("Servo move timeout")
            self.reverse_moving = False
            
            return
    
        try:
            servo_ready = self._check_servo_ready()
            if not servo_ready:
                    self.emit_step_status("servo_move", False, "Servo not ready for reverse1- safety checks failed")
                    self.reverse_moving = False
                    return

            if self.servo_control.is_connected and self.servo_control.is_servo_on:
                # if self.servco_control.current_state == 1 :
                    if self.servo_control.get_position() <= -100:
                        self.rev_move_timer.stop()
                        self.emit_step_status("servo_move", False, "Servo not ready for reverse2- safety checks failed")
                        self.servo_control.home()
                        self.RollChangeHomeDone2 = False
                        # Reset states and go back to step 1
                        for key, lbl in self.status_labels.items():
                            lbl.setText(f"{lbl.text().split(':')[0]}:")
                            lbl.setStyleSheet("font-size: 13px; font-weight: bold; color: black;")
                        self._current_step = 1
                        self.currentStepChanged.emit(self._current_step)
                        return
                    else:
                        return     
            else:
                self.emit_step_status("position_verification", False, f" reverse Position verification failed: Servo not connected")
                return        
        except ServoError as e:
            self.rev_move_timer_count += 1
            print(f"Servo move retry {self.rev_move_timer_count}/{self.max_rev_move_retries}: {str(e)}")
            # self._latch_fault(f"Servo move retry {self.rev_move_timer_count}/{self.max_rev_move_retries}: {str(e)}")
    

    
    
    # Add this callback method
    def _on_step29_timer_timeout(self):
               
        self.step29_timer_count += 1
        # elapsed_time = self.marking_poll_count_for_ok * 0.5 
        if self.step29_timer_count  >= self.max_step29_timer:
            self.step29_timer.stop()
            self._current_step = 30
            self.currentStepChanged.emit(self._current_step)

    def _on_step27_timer_timeout(self):
               
        self.step27_timer_count += 1
        # elapsed_time = self.marking_poll_count_for_ok * 0.5 
        if self.step27_timer_count  >= self.max_step27_timer:
            self.step27_timer.stop()
            self._current_step = 28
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
    
    # 3-second fault timer timeout handlers
    def _on_air_pressure_fault_timeout(self):
        """Handle air pressure fault after 3-second delay"""
        tag56 = self.tag_manager.get_address_by_description('AIR PRESSURE FAULT', 76)
        tag56_value = bool(self.tag_manager.get_value(tag56))
        if not tag56_value:  # Still faulty after 3 seconds
            self._latch_fault(f"Air Pressure Fault:\n Check Output 57, value: {tag56_value}")
        self.air_pressure_fault_start_time = None
    
    def _on_tesa_tape_fault_timeout(self):
        """Handle tesa tape fault after 3-second delay"""
        tesa_addr = self.tag_manager.get_address_by_description('TESA TAPE DETECTION SENSOR', 36)
        tesa_value = bool(self.tag_manager.get_value(tesa_addr))
        if not tesa_value:  # Still faulty after 3 seconds
            self._latch_fault(f"TESA Tape Fault:\n Check sensor, value: {tesa_value}")
        self.tesa_tape_fault_start_time = None
    
    def _on_emergency_fault_timeout(self):
        """Handle emergency fault after 3-second delay"""
        tag78 = self.tag_manager.get_address_by_description('PANEL EMERGENCY STOP', 109)
        tag78_value = bool(self.tag_manager.get_value(tag78))
        if tag78_value:  # Still faulty after 3 seconds
            self._latch_fault(f"Emergency stop Fault:\n Check Output 79, value: {tag78_value}")
        self.emergency_fault_start_time = None

    def _on_emergency_fault_timeout2(self):
        """Handle emergency fault after 3-second delay"""
        tag77 = self.tag_manager.get_address_by_description('BE EMERGENCY STOP',107)
        tag77_value = bool(self.tag_manager.get_value(tag77))
        if tag77_value:  # Still faulty after 3 seconds
            self._latch_fault(f"Emergency stop Fault:\n Check Output 78, value: {tag77_value}")
        self.emergency_fault_start_time2 = None        

    # Threading callback handlers for socket communication
    def _on_camera_worker_finished(self, function_name, success, response):
        """Handle camera worker thread completion"""
        try:
            if self._camera_thread:
                self._camera_thread.quit()
                self._camera_thread.wait()
                self._camera_thread = None
                self._camera_worker = None

            step = self._step_waiting_for_camera
            self._step_waiting_for_camera = None

            if function_name == "_camera_program_change":
                self._handle_camera_program_change_result(step, success, response)
            elif function_name == "_camera_compare":
                self._handle_camera_compare_result(step, success, response)
            elif function_name == "_camera_trg":
                self._handle_camera_trg_result(step, success, response)

        except Exception as e:
            print(f"[ERROR] Camera worker callback error: {e}")
            if self._step_waiting_for_camera:
                self.emit_step_status("camera_error", False, f"Camera callback error: {e}")

    def _on_laser_worker_finished(self, function_name, success, response, additional_data):
        """Handle laser worker thread completion"""
        try:
            if self._laser_thread:
                self._laser_thread.quit()
                self._laser_thread.wait()
                self._laser_thread = None
                self._laser_worker = None

            step = self._step_waiting_for_laser
            self._step_waiting_for_laser = None

            if function_name == "_check_laser_ready":
                self._handle_laser_ready_result(step, success, response, additional_data)
            elif function_name == "_check_laser_error":
                self._handle_laser_error_result(step, success, response, additional_data)
            elif function_name == "_job_change":
                self._handle_job_change_result(step, success, response, additional_data)
            elif function_name == "_send_wx_command":
                self._handle_wx_command_result(step, success, response, additional_data)
            elif function_name == "_compare_wx_command_with_rx":
                self._handle_wx_rx_compare_result(step, success, response, additional_data)
            elif function_name == "_laser_start_marking":
                self._handle_laser_start_marking_result(step, success, response, additional_data)

        except Exception as e:
            print(f"[ERROR] Laser worker callback error: {e}")
            if self._step_waiting_for_laser:
                self.emit_step_status("laser_error", False, f"Laser callback error: {e}")

    # Result handler methods for threaded operations
    def _handle_camera_program_change_result(self, step, success, response):
        """Handle camera program change result"""
        if success:
            self.emit_step_status("camera_program_change", True, f"Camera program changed: {response}")
            self._current_step = step + 1
            self.currentStepChanged.emit(self._current_step)
        else:
            self.emit_step_status("camera_program_change", False, f"Camera program change failed: {response}")

    def _handle_camera_compare_result(self, step, success, response):
        """Handle camera compare result"""
        if success:
            self.emit_step_status("camera_compare", True, f"Camera compare: {response}")
            self._current_step = step + 1
            self.currentStepChanged.emit(self._current_step)
        else:
            self.emit_step_status("camera_compare", False, f"Camera compare failed: {response}")

    def _handle_camera_trg_result(self, step, success, response):
        """Handle camera trigger result with original business logic"""
        if success:
            # Original business logic from step 112
            trg_data = response
            time.sleep(3)  # Wait for camera to stabilize (moved to main thread)
            
            if "1" in trg_data:
                ok_trg = True
            elif "0" in trg_data:
                ok_trg = False
            else:
                ok_trg = True
            
            self._set_status("camera_trg", ok_trg, f"response: {trg_data}")
            
            if not ok_trg:
                if not hasattr(self, 'label_joint_check_count'):
                    self.label_joint_check_count = 0
                self.label_joint_check_count += 1
                self._current_step = 112
                if self.label_joint_check_count >= 2:
                    self._current_step = 113
                    self._servo_moving_for_joint = False
                    self._servo_read_pos_for_joint = False
                return
            
            self._current_step = 12
            self.currentStepChanged.emit(self._current_step)
        else:
            self.emit_step_status("camera_trg", False, f"Camera trigger failed: {response}")

    def _handle_laser_ready_result(self, step, success, response, laser_ready):
        """Handle laser ready check result"""
        if success and laser_ready:
            self.emit_step_status("laser_ready", True, "Laser is ready")
            self._current_step = step + 1
            self.currentStepChanged.emit(self._current_step)
        else:
            self.emit_step_status("laser_ready", False, f"Laser not ready: {response}")

    def _handle_laser_error_result(self, step, success, response, laser_error):
        """Handle laser error check result"""
        if success and not laser_error:
            self.emit_step_status("laser_error", True, "No laser errors")
            self._current_step = step + 1
            self.currentStepChanged.emit(self._current_step)
        else:
            self.emit_step_status("laser_error", False, f"Laser error detected: {response}")

    def _handle_job_change_result(self, step, success, response, job_number):
        """Handle job change result"""
        if success:
            wx_text, rx_text = response
            self.emit_step_status("job_change", True, f"Job changed to {job_number}: WX={wx_text}, RX={rx_text}")
            self._current_step = step + 1
            self.currentStepChanged.emit(self._current_step)
        else:
            wx_text, rx_text = response
            self.emit_step_status("job_change", False, f"Job change failed: WX={wx_text}, RX={rx_text}")

    def _handle_wx_command_result(self, step, success, response, wx_cmd):
        """Handle WX command result"""
        if success:
            self.emit_step_status("wx_command", True, f"WX command sent: {wx_cmd} -> {response}")
            self._current_step = step + 1
            self.currentStepChanged.emit(self._current_step)
        else:
            self.emit_step_status("wx_command", False, f"WX command failed: {wx_cmd} -> {response}")

    def _handle_wx_rx_compare_result(self, step, success, response, wx_cmd):
        """Handle WX/RX compare result"""
        if success:
            self.emit_step_status("wx_rx_compare", True, f"WX/RX compare: {response}")
            self._current_step = step + 1
            self.currentStepChanged.emit(self._current_step)
        else:
            self.emit_step_status("wx_rx_compare", False, f"WX/RX compare failed: {response}")

    def _handle_laser_start_marking_result(self, step, success, response, mark_cmd):
            """Handle laser start marking result with original business logic"""
        # if success and "OK" in response:
            # Command successful - DON'T reset retry counter yet (wait for marking completion)
            self.marking_running = True
            self.append_status_log(f"🔧 DEBUG: Command successful, keeping retry_count = {self.laser_marking_retry_count} until marking completes")
            self.emit_step_status("mark_command", success, response)
            
            # Original business logic for setting modbus outputs
            try:
                printing_ok_addr = self.tag_manager.get_address_by_description('PRINTING OK', 101)
                printing_ok_val = bool(self.tag_manager.get_value(printing_ok_addr))
                printing_not_ok_addr = self.tag_manager.get_address_by_description('PRINTING NOT OK', 105)
                printing_not_ok_val = bool(self.tag_manager.get_value(printing_not_ok_addr))
                
                if printing_not_ok_val:
                    self.modbus_io.write_output(printing_not_ok_addr, False)
                    self.tag_manager.set_value(printing_not_ok_addr, False)
                if not printing_ok_val:
                    self.modbus_io.write_output(printing_ok_addr, True)
                    self.tag_manager.set_value(printing_ok_addr, True)
            except Exception:
                pass
            
            fume_ext_addr = self.tag_manager.get_address_by_description('FUME EXTRACTOR START', 115)
            fume_ext_addr_value = bool(self.tag_manager.get_value(fume_ext_addr))
            if not fume_ext_addr_value:
                self.modbus_io.write_output(fume_ext_addr, True)
                self.tag_manager.set_value(fume_ext_addr, True)
                self.emit_step_status("fume_ext_on", True, f"Fume extractor started (Address: {fume_ext_addr})")
            
            self._current_step = 191
            self.currentStepChanged.emit(self._current_step)
        # else:
        #     # Increment retry counter and handle retry logic
        #     old_count = self.laser_marking_retry_count
        #     self.laser_marking_retry_count += 1
        #     self.append_status_log(f"🔧 DEBUG: Retry count incremented from {old_count} to {self.laser_marking_retry_count}")
        #     error_msg = f"Laser command failed (attempt {self.laser_marking_retry_count}/3): {response}"
        #     self.emit_step_status("mark_command", False, error_msg)
        #     self.append_status_log(error_msg)
        #     self.append_status_log(f"🔧 DEBUG: Returning from Step 19, will retry with count = {self.laser_marking_retry_count}")
        #     # Stay in current step for retry

    # Helper methods to start worker threads
    def _start_camera_worker(self, function_name, prog_num=None):
        """Start camera worker thread for socket communication"""
        if self._camera_thread and self._camera_thread.isRunning():
            return False  # Already running
        
        if not self.camera_control:
            return False
        
        self._camera_thread = QThread()
        self._camera_worker = CameraWorker(self.camera_control, function_name, prog_num)
        self._camera_worker.moveToThread(self._camera_thread)
        
        self._camera_thread.started.connect(self._camera_worker.run)
        self._camera_worker.finished.connect(self._on_camera_worker_finished)
        
        self._camera_thread.start()
        return True

    def _start_laser_worker(self, function_name, command=None, job_number=None, wx_cmd=None):
        """Start laser worker thread for socket communication"""
        if self._laser_thread and self._laser_thread.isRunning():
            return False  # Already running
        
        if not self.laser_control:
            return False
        
        self._laser_thread = QThread()
        self._laser_worker = LaserWorker(self.laser_control, function_name, command, job_number, wx_cmd)
        self._laser_worker.moveToThread(self._laser_thread)
        
        self._laser_thread.started.connect(self._laser_worker.run)
        self._laser_worker.finished.connect(self._on_laser_worker_finished)
        
        self._laser_thread.start()
        return True
    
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
        
        marking = self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING', 69))
        marking_done_tag = self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING COMPLETE', 70))
        
        # ✅ IMMEDIATE DETECTION: If marking stopped and completion detected
        if not marking and marking_done_tag:
            self.marking_timer_for_cross.stop()
            self.append_status_log(f"✅ OK marking completion detected after {elapsed_time:.1f}s")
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
        
# #   old working start herer ======================================
        
#     def _poll_marking_done_for_ok(self):
#         """Enhanced polling with 45-second timeout, modbus failure handling, and immediate detection"""
#         self.marking_poll_count_for_ok += 1
#         elapsed_time = self.marking_poll_count_for_ok * 0.1  # 100ms intervals
#         self._poll_marking_done_callback_running = True
        
#         # ✅ CHECK MODBUS HEALTH FIRST
#         if hasattr(self, 'is_modbus_failed_during_marking') and self.is_modbus_failed_during_marking():
#             self.marking_timer_for_ok.stop()
#             error_msg = f"❌ Modbus communication failed during marking after {elapsed_time:.1f}s"
#             self.append_status_log(error_msg)
#             self.emit_step_status("laser_mark_trigger", False, error_msg)
            
#             # Increment retry counter for modbus failure
#             if not hasattr(self, 'laser_marking_retry_count'):
#                 self.laser_marking_retry_count = 0
#             self.laser_marking_retry_count += 1
            
#             if self.laser_marking_retry_count >= 3:
#                 fault_msg = f"Laser marking failed after {self.laser_marking_retry_count} attempts due to modbus failures"
#                 self._latch_fault(fault_msg)
#                 self.laser_marking_retry_count = 0
#                 return
#             else:
#                 retry_msg = f"⚠️ Modbus failure (attempt {self.laser_marking_retry_count}/3) - retrying marking"
#                 self.append_status_log(retry_msg)
#                 self._current_step = 19  # Retry from step 19
#                 return
        
#         # Log progress every 2 seconds
#         if self.marking_poll_count_for_ok % 20 == 0:  # Every 2 seconds (20 * 100ms)
#             if hasattr(self, 'get_marking_timeout_status'):
#                 marking_status = self.get_marking_timeout_status()
#                 status_msg = f"OK marking detection: {elapsed_time:.1f}s elapsed"
#                 if marking_status['marking_started']:
#                     status_msg += " (marking started)"
#                 else:
#                     status_msg += " (waiting for marking to start)"
#                 self.append_status_log(status_msg)
#             else:
#                 self.append_status_log(f"OK marking detection: {elapsed_time:.1f}s elapsed, waiting for completion...")
        
#         # ✅ IMMEDIATE DETECTION: Read FRESH modbus values directly
#         try:
#             # Read fresh values from modbus - don't rely on cached values
#             marking_addr = self.tag_manager.get_address_by_description('LASER MARKING', 41)
#             marking_done_addr = self.tag_manager.get_address_by_description('LASER MARKING COMPLETE', 42)
            
#             current_marking = bool(self.tag_manager.get_value(marking_addr)) if marking_addr else False
#             current_marking_done = bool(self.tag_manager.get_value(marking_done_addr)) if marking_done_addr else False
            
#             # Log fresh reads every 5 seconds to avoid spam
#             if self.marking_poll_count_for_ok % 50 == 0:  # Every 5 seconds (50 * 100ms)
#                 self.append_status_log(f"🔍 Fresh modbus read: MARKING={current_marking}, COMPLETE={current_marking_done}")
            
#             # Enhanced detection: marking stopped AND completion detected
#             # STRICT VALIDATION: Only proceed if marking actually started at some point
#             if not current_marking and current_marking_done:
#                 # Additional check: ensure marking actually started (not just old cached values)
#                 marking_started = (hasattr(self, 'is_marking_started') and self.is_marking_started()) or getattr(self, '_marking_ever_detected', False)
                
#                 if marking_started or elapsed_time > 5.0:  # Allow if marking was detected OR after 5 seconds
#                     self.Marking_done = True
#                     self.marking_running = False
#                     if hasattr(self, '_laser_marking_done'):
#                         self._laser_marking_done = False
                    
#                     # ✅ NOW reset retry counter - marking fully completed successfully
#                     if hasattr(self, 'laser_marking_retry_count'):
#                         old_count = self.laser_marking_retry_count
#                         self.laser_marking_retry_count = 0
#                         self.append_status_log(f"🔧 DEBUG: Marking SUCCESS - reset retry_count from {old_count} to 0")
                    
#                     self.marking_timer_for_ok.stop()
#                     self.append_status_log(f"✅ OK marking completion detected after {elapsed_time:.1f}s (FRESH READ)")
#                     self.emit_step_status("laser_mark_trigger", True, f"Marking done within timeout {elapsed_time:.1f}s - proceeding")
#                     self._current_step = 20
#                     self.currentStepChanged.emit(self._current_step)
#                     return
#                 else:
#                     self.append_status_log(f"⚠️ Marking complete signal detected but marking never started - ignoring")
            
#             # Track if marking was ever detected during this cycle
#             if current_marking and not getattr(self, '_marking_ever_detected', False):
#                 self._marking_ever_detected = True
#                 self.append_status_log(f"✅ Marking activity detected at {elapsed_time:.1f}s")
            
#             # Also check if marking never started after command was sent
#             if not current_marking and not current_marking_done and elapsed_time > 10.0:
#                 self.append_status_log(f"⚠️ No marking activity detected after {elapsed_time:.1f}s - marking may have failed to start")
                
#         except Exception as e:
#             self.append_status_log(f"❌ Error reading fresh modbus values: {e}")
#             # Fall back to cached values
#             if hasattr(self, '_laser_marking_running') and hasattr(self, '_laser_marking_done'):
#                 if not self._laser_marking_running and self._laser_marking_done:
#                     self.Marking_done = True
#                     self.marking_running = False
#                     self._laser_marking_done = False
                    
#                     # ✅ Reset retry counter - marking completed successfully (cached)
#                     if hasattr(self, 'laser_marking_retry_count'):
#                         old_count = self.laser_marking_retry_count
#                         self.laser_marking_retry_count = 0
#                         self.append_status_log(f"🔧 DEBUG: Marking SUCCESS (cached) - reset retry_count from {old_count} to 0")
                    
#                     self.marking_timer_for_ok.stop()
#                     self.append_status_log(f"✅ OK marking completion detected after {elapsed_time:.1f}s (CACHED)")
#                     self.emit_step_status("laser_mark_trigger", True, f"Marking done within timeout {elapsed_time:.1f}s - proceeding")
#                     self._current_step = 20
#                     self.currentStepChanged.emit(self._current_step)
#                     return
        
#         # ✅ CHECK FOR MARKING START TIMEOUT (5 seconds)
#         if hasattr(self, 'get_marking_timeout_status'):
#             marking_status = self.get_marking_timeout_status()
#             if marking_status['timeout_triggered'] and not marking_status['marking_started']:
#                 self.append_status_log("⚠️ Marking command timeout detected - marking not started within 5 seconds")
#                 # The lasermarking_check function already handles the retry logic for this case
        
#         # ✅ 45-SECOND TIMEOUT: Handle timeout with retry logic
#         if self.marking_poll_count_for_ok >= self.max_marking_polls_for_ok:
#             self.marking_timeout_done = True
#             self.Marking_done = False
#             self.marking_running = False
#             self.marking_timer_for_ok.stop()
            
#             # Check if marking never started vs started but didn't complete
#             if hasattr(self, 'get_marking_timeout_status'):
#                 marking_status = self.get_marking_timeout_status()
#                 if not marking_status['marking_started']:
#                     timeout_reason = "Marking never started"
#                 else:
#                     timeout_reason = "Marking started but didn't complete"
#             else:
#                 timeout_reason = "Marking timeout"
            
#             # Increment retry counter for timeout
#             if not hasattr(self, 'laser_marking_retry_count'):
#                 self.laser_marking_retry_count = 0
#             self.laser_marking_retry_count += 1
            
#             # Check if maximum retries exceeded
#             if self.laser_marking_retry_count >= 3:
#                 error_msg = f"Laser marking timeout after {self.laser_marking_retry_count} attempts (45s each). {timeout_reason}. Marking failed."
#                 self.append_status_log(f"❌ {error_msg}")
#                 self.emit_step_status("laser_mark_trigger", False, error_msg)
#                 self._latch_fault(error_msg)
#                 self.laser_marking_retry_count = 0  # Reset for next cycle
#                 if hasattr(self, 'reset_marking_state'):
#                     self.reset_marking_state()  # Reset marking detection state
#                 return
#             else:
#                 # Retry laser marking
#                 retry_msg = f"⏰ Laser marking timeout after 45s (attempt {self.laser_marking_retry_count}/3) - {timeout_reason} - retrying"
#                 self.append_status_log(retry_msg)
#                 self.emit_step_status("laser_mark_trigger", False, retry_msg)
#                 if hasattr(self, 'reset_marking_state'):
#                     self.reset_marking_state()  # Reset marking detection state for retry
#                 self._current_step = 19  # Go back to step 19 for retry
#                 self.currentStepChanged.emit(self._current_step)
#                 return    
        
# #   old working start herer ======================================

# new mark checking code copy from mes_marking.py  start  herer====================
    def _poll_marking_done_for_ok(self):
        """Enhanced polling with fast signal capture support - SAME BUSINESS LOGIC"""
        self.marking_poll_count_for_ok += 1
        elapsed_time = self.marking_poll_count_for_ok * 0.1  # 100ms intervals
        self._poll_marking_done_callback_running = True
        
        # ✅ CHECK FAST CAPTURE FIRST - This is the only new addition
        if self._marking_complete_signal_captured:
            self.Marking_done = True
            self.marking_running = False
            self._laser_marking_done = False
            
            # ✅ Reset retry counter - marking fully completed successfully
            if hasattr(self, 'laser_marking_retry_count'):
                old_count = self.laser_marking_retry_count
                self.laser_marking_retry_count = 0
                self.append_status_log(f"🔧 DEBUG: Marking SUCCESS (FAST CAPTURE) - reset retry_count from {old_count} to 0")
            
            capture_delay = time.time() - self._marking_complete_capture_time if self._marking_complete_capture_time else 0
            self.marking_timer_for_ok.stop()
            self.append_status_log(f"✅ FAST CAPTURE: Marking completion confirmed after {elapsed_time:.1f}s (captured {capture_delay:.2f}s ago)")
            self.emit_step_status("laser_mark_trigger", True, f"Marking done via fast capture - proceeding")
            
            # Reset the capture flag for next cycle
            self._marking_complete_signal_captured = False
            self._marking_complete_capture_time = None
            
            self._current_step = 20
            self.currentStepChanged.emit(self._current_step)
            return
        
        # ✅ CHECK MODBUS HEALTH FIRST
        if self.is_modbus_failed_during_marking():
            self.marking_timer_for_ok.stop()
            error_msg = f"❌ Modbus communication failed during marking after {elapsed_time:.1f}s"
            self.append_status_log(error_msg)
            self.emit_step_status("laser_mark_trigger", False, error_msg)
            
            # Increment retry counter for modbus failure
            if not hasattr(self, 'laser_marking_retry_count'):
                self.laser_marking_retry_count = 0
            self.laser_marking_retry_count += 1
            
            if self.laser_marking_retry_count >= 3:
                fault_msg = f"Laser marking failed after {self.laser_marking_retry_count} attempts due to modbus failures"
                self._latch_fault(fault_msg)
                self.laser_marking_retry_count = 0
                return
            else:
                retry_msg = f"⚠️ Modbus failure (attempt {self.laser_marking_retry_count}/3) - retrying marking"
                self.append_status_log(retry_msg)
                self._current_step = 19  # Retry from step 19
                return
        
        # Log progress every 2 seconds
        if self.marking_poll_count_for_ok % 20 == 0:  # Every 2 seconds (20 * 100ms)
            marking_status = self.get_marking_timeout_status()
            status_msg = f"OK marking detection: {elapsed_time:.1f}s elapsed"
            if marking_status['marking_started']:
                status_msg += " (marking started)"
            else:
                status_msg += " (waiting for marking to start)"
            self.append_status_log(status_msg)
        
        # ✅ IMMEDIATE DETECTION: Read FRESH modbus values directly
        try:
            # Read fresh values from modbus - don't rely on cached values
            marking_addr = self.tag_manager.get_address_by_description('LASER MARKING', 69)
            marking_done_addr = self.tag_manager.get_address_by_description('LASER MARKING COMPLETE', 70)
            
            current_marking = bool(self.tag_manager.get_value(marking_addr)) if marking_addr else False
            current_marking_done = bool(self.tag_manager.get_value(marking_done_addr)) if marking_done_addr else False
            
            # Log fresh reads every 5 seconds to avoid spam
            if self.marking_poll_count_for_ok % 50 == 0:  # Every 5 seconds (50 * 100ms)
                self.append_status_log(f"🔍 Fresh modbus read: MARKING={current_marking}, COMPLETE={current_marking_done}")
            
            # Enhanced detection: marking stopped AND completion detected
            # STRICT VALIDATION: Only proceed if marking actually started at some point
            if not current_marking and current_marking_done:
                # Additional check: ensure marking actually started (not just old cached values)
                marking_started = self.is_marking_started() or getattr(self, '_marking_ever_detected', False)
                
                if marking_started or elapsed_time > 5.0:  # Allow if marking was detected OR after 5 seconds
                    self.Marking_done = True
                    self.marking_running = False
                    self._laser_marking_done = False
                    
                    # ✅ NOW reset retry counter - marking fully completed successfully
                    if hasattr(self, 'laser_marking_retry_count'):
                        old_count = self.laser_marking_retry_count
                        self.laser_marking_retry_count = 0
                        self.append_status_log(f"🔧 DEBUG: Marking SUCCESS - reset retry_count from {old_count} to 0")
                    
                    self.marking_timer_for_ok.stop()
                    self.append_status_log(f"✅ OK marking completion detected after {elapsed_time:.1f}s (FRESH READ)")
                    self.emit_step_status("laser_mark_trigger", True, f"Marking done within timeout {elapsed_time:.1f}s - proceeding")
                    self._current_step = 20
                    self.currentStepChanged.emit(self._current_step)
                    return
                else:
                    self.append_status_log(f"⚠️ Marking complete signal detected but marking never started - ignoring")

            # Track if marking was ever detected during this cycle
            if current_marking and not getattr(self, '_marking_ever_detected', False):
                self._marking_ever_detected = True
                self.append_status_log(f"✅ Marking activity detected at {elapsed_time:.1f}s")
            # Define region code to time mapping
            REGION_TIMES = {
                172: 35.0,
                756: 35.0,
                171: 41.0,
                175: 20.0,
                176: 20.0,
                163: 20.0,
                161: 41.0,
                167: 20.0,
                168: 20.0,
                169: 20.0,
                170: 20.0
            }            

            # Get region code with default to handle None case
            region_code = self.label_cfg.get('region_code')
            if region_code is not None:
                try:
                    region_code = int(region_code)  # Convert to integer
                    if region_code in REGION_TIMES:
                        required_time_mark = REGION_TIMES[region_code]
                    elif 161 < region_code < 171:
                        required_time_mark = 25.0
                    else:
                        required_time_mark = 41.0  # Default value
                except (ValueError, TypeError):
                    # Handle case where region_code can't be converted to int
                    required_time_mark = 41.0  # Default value
            else:
                required_time_mark = 41.0  # Default value if region_code is None
                     

            if self._marking_ever_detected and elapsed_time > required_time_mark and not current_marking:
                self._current_step = 20
                self.currentStepChanged.emit(self._current_step)
                self.marking_timeout_done = True
                self.Marking_done = True
                self.marking_running = False
                self._laser_marking_done = False
                self.marking_timer_for_ok.stop()
                error_msg = f"region {region_code} Laser marking started and stopped considering Mark Done time= {elapsed_time}"
                self.append_status_log(f"❌ {error_msg}")
                self.emit_step_status("laser_mark_trigger", True, error_msg)
                if hasattr(self, 'laser_marking_retry_count'):
                    old_count = self.laser_marking_retry_count
                    self.laser_marking_retry_count = 0
                    self.append_status_log(f"🔧 DEBUG: Marking SUCCESS - reset retry_count from {old_count} to 0")
                return            

            # Also check if marking never started after command was sent
            if not current_marking and not current_marking_done and elapsed_time > 10.0:
                self.append_status_log(f"⚠️ No marking activity detected after {elapsed_time:.1f}s - marking may have failed to start")
                
        except Exception as e:
            self.append_status_log(f"❌ Error reading fresh modbus values: {e}")
            QMessageBox.warning(self, "Error", f"❌ Error reading fresh modbus values: {e}")
            # Fall back to cached values
            if not self._laser_marking_running and self._laser_marking_done:
                self.Marking_done = True
                self.marking_running = False
                self._laser_marking_done = False
                
                # ✅ Reset retry counter - marking completed successfully (cached)
                if hasattr(self, 'laser_marking_retry_count'):
                    old_count = self.laser_marking_retry_count
                    self.laser_marking_retry_count = 0
                    self.append_status_log(f"🔧 DEBUG: Marking SUCCESS (cached) - reset retry_count from {old_count} to 0")
                
                self.marking_timer_for_ok.stop()
                self.append_status_log(f"✅ OK marking completion detected after {elapsed_time:.1f}s (CACHED)")
                self.emit_step_status("laser_mark_trigger", True, f"Marking done within timeout {elapsed_time:.1f}s - proceeding")
                self._current_step = 20
                self.currentStepChanged.emit(self._current_step)
                return
        
        # ✅ CHECK FOR MARKING START TIMEOUT (5 seconds)
        marking_status = self.get_marking_timeout_status()
        if marking_status['timeout_triggered'] and not marking_status['marking_started']:
            self.append_status_log("⚠️ Marking command timeout detected - marking not started within 5 seconds")
            # The lasermarking_check function already handles the retry logic for this case
        
        # ✅ 45-SECOND TIMEOUT: Handle timeout with retry logic
        if self.marking_poll_count_for_ok >= self.max_marking_polls_for_ok:
            if self._marking_ever_detected:
                self._current_step = 20
                self.currentStepChanged.emit(self._current_step)
                self.marking_timeout_done = True
                self.Marking_done = True
                self.marking_running = False
                self.marking_timer_for_ok.stop()
                error_msg = f"Laser marking started but Marking Complete Signal Not came {elapsed_time} "
                self.append_status_log(f"❌ {error_msg}")
                self.emit_step_status("laser_mark_trigger", True, error_msg)
                return

            self.marking_timeout_done = True
            self.Marking_done = False
            self.marking_running = False
            self.marking_timer_for_ok.stop()
            
            # Check if marking never started vs started but didn't complete
            if not marking_status['marking_started']:
                timeout_reason = "Marking never started"
            else:
                timeout_reason = "Marking started but didn't complete"
            
            # Increment retry counter for timeout
            if not hasattr(self, 'laser_marking_retry_count'):
                self.laser_marking_retry_count = 0
            self.laser_marking_retry_count += 1

            if self.laser_marking_retry_count >= 2 and self.laser_marking_retry_count < 3:
                self._last_job_number = "0000"
                self._current_step = 13  # Go back to step 19 for retry
                self.currentStepChanged.emit(self._current_step)
                self.emit_step_status("laser_mark_trigger", False, f"retrying with changing job try coutn = {self.laser_marking_retry_count} and  time{elapsed_time:.1f}")
                return

            # Check if maximum retries exceeded
            if self.laser_marking_retry_count >= 3:

                error_msg = f"Laser marking timeout after {self.laser_marking_retry_count} attempts ({elapsed_time}  seconds each). {timeout_reason}. Marking failed."
                self.append_status_log(f"❌ {error_msg}")
                self.emit_step_status("laser_mark_trigger", False, error_msg)
                self._latch_fault(error_msg)
                self._last_job_number = "0000"
                self._current_step = 13  # Go back to step 19 for retry
                self.currentStepChanged.emit(self._current_step)
                self.laser_marking_retry_count = 0  # Reset for next cycle
                self.reset_marking_state_new()  # Reset marking detection state
                return
            else:
                # Retry laser marking
                retry_msg = f"⏰ Laser marking timeout after  {elapsed_time} (attempt {self.laser_marking_retry_count}/3) - {timeout_reason} - retrying"
                self.append_status_log(retry_msg)
                self.emit_step_status("laser_mark_trigger", False, retry_msg)
                self.reset_marking_state_new()  # Reset marking detection state for retry
                self._current_step = 19  # Go back to step 19 for retry
                self.currentStepChanged.emit(self._current_step)
                return
    #    modbus health update---------------
    def lasermarking_check(self):
        try:
            # Get modbus health status
            health = self.modbus_poller.get_polling_health()
            modbus_ok = health.get('ok', False) if health else False
            
            if not modbus_ok:
                self._modbus_failed_during_marking = True
                print("⚠️ Modbus failed during marking check")
                return
            else:
                self._modbus_failed_during_marking = False
            
            # marking = self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING', 41))
            # marking_done_tag = self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING COMPLETE', 42))
            
            # current_time = time.time()
            
            # Check if marking started (transition from False to True)
            # if marking and not self._marking_started:
            #     self._marking_started = True
            #     self._marking_start_time = current_time
            #     self._marking_timeout_triggered = False
            #     print(f"✅ Marking started detected at {datetime.datetime.now().strftime('%H:%M:%S')}")
            
            # # Check for 5-second timeout if marking command given but not started
            # if hasattr(self, 'wx') and getattr(self, 'startmarking', 0) == 1:
            #     if not self._marking_started and self._marking_start_time is None:
            #         # First time startmarking=1 detected, start timeout
            #         self._marking_start_time = current_time
            #         print("⏱️ Marking command given, starting 5-second timeout")
            #     elif not self._marking_started and self._marking_start_time is not None:
            #         # Check if 5 seconds have passed without marking starting
            #         if current_time - self._marking_start_time >= 5.0 and not self._marking_timeout_triggered:
            #             self._marking_timeout_triggered = True
            #             print("⚠️ Marking timeout: 5 seconds passed without marking start, triggering again")
            #             # Reset for next attempt
            #             self._marking_start_time = current_time
                        # You can add additional logic here to re-trigger marking
            
            # Reset timeout tracking when marking actually starts
            # if self._marking_started:
            #     self._marking_timeout_triggered = False
            
            # # Update marking states
            # self._laser_marking_running = marking 
            # if marking_done_tag:
            #     self._laser_marking_done = marking_done_tag
            #     # Reset marking started flag when marking is complete
            #     if self._marking_started:
            #         self._marking_started = False
            #         self._marking_start_time = None
            #         print(f"✅ Marking completed at {datetime.datetime.now().strftime('%H:%M:%S')}")
                    
        except Exception as e:
            print(f"❌ Error in lasermarking_check: {e}")
            self._modbus_failed_during_marking = True 
    
    def is_modbus_failed_during_marking(self):
        """Check if modbus failed during marking process"""
        return getattr(self, '_modbus_failed_during_marking', False)
    
    def is_marking_started(self):
        """Check if marking has started"""
        return getattr(self, '_marking_started', False)
    
    def get_marking_timeout_status(self):
        """Get marking timeout status"""
        return {
            'timeout_triggered': getattr(self, '_marking_timeout_triggered', False),
            'marking_started': getattr(self, '_marking_started', False),
            'start_time': getattr(self, '_marking_start_time', None),
            'modbus_failed': getattr(self, '_modbus_failed_during_marking', False)
        }
    
    def reset_marking_state(self):
        """Reset all marking-related states"""
        self._marking_started = False
        self._marking_start_time = None
        self._marking_timeout_triggered = False
        self._modbus_failed_during_marking = False
        print("🔄 Marking state reset")
            
    def modbus_health_update(self):
        health = self.modbus_poller.get_polling_health()
        if health:
            self.modbus_health  = health.get('ok')
            if not health.get('ok'):
                print("modbus not connected")
                return
            else:
                pass

    def reset_marking_state_new(self):
        """Reset all marking state variables including fast capture"""
        self._marking_complete_signal_captured = False
        self._marking_complete_capture_time = None
        self._marking_ever_detected = False
        self.marking_running = False
        self.Marking_done = False
        self._laser_marking_done = False

        """Reset all marking-related states"""
        self._marking_started = False
        self._marking_start_time = None
        self._marking_timeout_triggered = False
        self._modbus_failed_during_marking = False
        print("🔄 Marking state reset")

# new mark checking code copy from mes_marking.py  end  herer====================

    def _after_marking_done_for_cross(self):
        # Only move servo after marking is done
        if getattr(self, 'servo_bypass_check_mode', False):
            self.emit_step_status("servo_move", True, "Servo bypass mode active, skipping servo move.")
            self.emit_step_status("cutting", True, "Servo bypass mode active, skipping cutting.")
            # Do NOT return here; let the function continue
        else:
            # ✅ COMPREHENSIVE SERVO SAFETY CHECKS BEFORE MOVEMENT
            servo_ready = self._check_servo_ready()
            if not servo_ready:
                self.emit_step_status("servo_move", False, "Servo not ready - safety checks failed")
                return 
            
            # Get position from label configuration
            # vin = self.vin_input.text().strip()
            # Use stored instance variables
            if not hasattr(self, 'wx_cmd') or not hasattr(self, 'label_cfg') or not hasattr(self, 'mes_row'):
                error_msg = "Missing WX command data in servo move"
                self.emit_step_status("servo_move", False, error_msg)
                self._latch_fault(error_msg)
                return False
            pos = self.label_cfg.get('cut_pos_black', '0') if self.label_cfg else '0'
            
            # ✅ ENHANCED SERVO MOVEMENT WITH POSITION VERIFICATION
            try:
                self.servo_control.move_absolute(float(pos))
                self.emit_step_status("servo_move", True, f"Moving to position {pos} for cross mark")
                
                # Start position verification and cutting sequence
                self._start_position_verification(pos, self._after_cutting_completed_cross)
                
            except Exception as e:
                error_msg = f"Servo movement failed: {str(e)}"
                self.emit_step_status("servo_move", False, error_msg)
                self._show_servo_popup("Servo Movement Error", error_msg, "error")
                return
            
            # --- Bin2 select coil output ---
            bin2_addr = self.tag_manager.get_address_by_description('BIN2 SELECT')
            if bin2_addr is not None:
                # Method 1: Direct hardware write
                if self.modbus_io:
                    result = self.modbus_io.write_output(bin2_addr, True)
                    print(f"[DEBUG] Auto Mode Write: BIN2 SELECT -> address {bin2_addr}, value True, result: {result}")
                
                # Method 2: Update tag manager
                self.tag_manager.set_value(bin2_addr, True)
                QTimer.singleShot(500, lambda: self._clear_bin2_selection(bin2_addr))
            else:
                self.append_status_log("Warning: BIN2 SELECT tag not found. Bin2 coil not set.")
            self.emit_step_status("bin_select", True, "Bin2 selected")
            # ✅ CLEAR VIN NUMBER AFTER BIN2 SELECTION
            # self.vin_input.clear()
            self.append_status_log("VIN number cleared after Bin2 selection")
            
            def after_cut():
                # ✅ HOME POSITION AFTER CUTTING COMPLETED
                try:
                    if self.servo_control:
                        self.servo_control.home()
                        self.append_status_log("Servo returned to home position after cutting")
                        self._show_servo_popup("Servo Home", "Servo returned to home position", "info")
                except Exception as e:
                    error_msg = f"Servo home failed after cutting: {str(e)}"
                    self.append_status_log(error_msg)
                    self._show_servo_popup("Servo Home Error", error_msg, "warning")
                
                self.emit_step_status("cutting", True, "Cutting done")
                # Store VIN data with NG status after cutting is done
                vin = self.vin_input.text().strip()
                if vin:
                    self._store_vin_to_processed_table(vin, "NG")
                # ✅ CLEAR VIN NUMBER AFTER CUTTING IS DONE
                # self.vin_input.clear()
                self.append_status_log("VIN number cleared after cutting completion")
                self._current_step = 1  # Reset for next cycle
            
            if not self._trigger_cut(on_cut_complete=after_cut, step_name="Cross Mark"):
                return


    def _after_cutting_completed_cross(self):
        """Callback after cutting is completed for cross mark"""
        try:
            # Move servo to home position
            if self.servo_control:
                self.servo_control.home()
                self.append_status_log("Servo returned to home position after cross cutting")
                self._show_servo_popup("Servo Home", "Servo returned to home position", "info")
        except Exception as e:
            error_msg = f"Servo home failed after cross cutting: {str(e)}"
            self.append_status_log(error_msg)
            self._show_servo_popup("Servo Home Error", error_msg, "warning")
        
        self.emit_step_status("cutting", True, "Cross cutting completed")
        
        # Store VIN data with NG status after cutting is done
        vin = self.vin_input.text().strip()
        if vin:
            self._store_vin_to_processed_table(vin, "NG")
        
        # Clear VIN number after cutting is done
        # self.vin_input.clear()
        self.append_status_log("VIN number cleared after cross cutting completion")
        
        # ✅ FIXED: Set step to 1 only after cutting is completely done
        self._current_step = 1
        # ✅ CLEAR FLAG: Now that cutting is complete, allow main function to proceed
        self._cross_marking_callback_running = False

    def _after_cutting_completed_ok(self):
        """Callback after cutting is completed for OK mark"""
        try:
            # Move servo to home position
            if self.servo_control:
                self.servo_control.home()
                self.append_status_log("Servo returned to home position after OK cutting")
                self._show_servo_popup("Servo Home", "Servo returned to home position", "info")
        except Exception as e:
            error_msg = f"Servo home failed after OK cutting: {str(e)}"
            self.append_status_log(error_msg)
            self._show_servo_popup("Servo Home Error", error_msg, "warning")
        
        self.emit_step_status("cutting", True, "OK cutting completed")
        
        # Store VIN data with OK status after cutting is done
        vin = self.vin_input.text().strip()
        if vin:
            self._store_vin_to_processed_table(vin, "OK")
        
        # Clear VIN number after cutting is done
        # self.vin_input.clear()
        self.append_status_log("VIN number cleared after OK cutting completion")
        
        # ✅ FIXED: Set step to 1 only after cutting is completely done
        self._current_step = 1
        # ✅ CLEAR FLAG: Now that cutting is complete, allow main function to proceed
        self._ok_marking_callback_running = False
        self._poll_marking_done_callback_running = False
        
    def _activate_servo(self):
            
        try:
            # Only move servo after marking is done
            if getattr(self, 'servo_bypass_check_mode', False):
                self.emit_step_status("servo_move", True, "Servo bypass mode active, skipping servo move.")
                self.emit_step_status("cutting", True, "Servo bypass mode active, skipping cutting.")
                # Do NOT return here; let the function continue
            else:

                # ✅ COMPREHENSIVE SERVO SAFETY CHECKS BEFORE MOVEMENT
                servo_ready = self._check_servo_ready()
                if not servo_ready:
                    self.emit_step_status("servo_move", False, "Servo not ready - safety checks failed")
                    self._servo_moving = False
                    return
                # servo_state = self.servo_control.get_state()
                # # if servo_state == 0:

                # if  self.servo_control.reconnect_dev == False:

                #   if servo_state == 0 or servo_state  == 3 or servo_state  == 11 :
                #      error_msg = f"Servo not in ready state (current: {servo_state}) - attempting reset"
                #      self._show_servo_popup("Servo State", error_msg, "warning")
                #      self.servo_control.reconnect_dev = True
                #      self.servo_control.wait_for_connect = False
                #      try:
                #         #  self.servo_control.__init__(0,0)
                #         #  self.self.servo_control.connect()
                          
                #         #  self.servo_control.reset()
                #         #  QTimer.singleShot(2000, lambda: self._check_servo_state_after_reset())
                #          return False  # Will re-check after reset
                #      except Exception as e:
                #          error_msg = f"Failed to reset servo: {str(e)}"
                #          self._show_servo_popup("Reset Failed", error_msg, "error")
                #          return False
                # if self.store_reconnect_dev:
                #     self.emit_step_status("servo_move", False, "Servo reconnecting")
                #     self._servo_moving = False
                #     time.sleep(10)
                #     self.store_reconnect_dev = False
                #     return

                # Get position from label configuration
                # vin = self.vin_input.text().strip()
                # wx_cmd, label_cfg, mes_row = self._build_wx_command(vin)
                wx_cmd, label_cfg, mes_row = self._build_wx_command(self.vin_memory)
                pos = label_cfg.get('cut_pos_black', '0') if label_cfg else '0'
                self._show_servo_popup("Servo Movement Error", label_cfg, f"error{self.vin_memory}")
                # if self._new_position_activate == False  and self.new_position > 0:
                #     pos = self.new_position
                #     self.new_recon = False
                #     self._new_position_activate = True
                #     self.emit_step_status("servo_move", True, f"Moving to new position {pos} for normal mark")

                # else:
                # ✅ ENHANCED SERVO MOVEMENT WITH POSITION VERIFICATION
                try:
                    servo_state = self.servo_control.get_state()
                    if  not servo_state == 5:
                        self.servo_control.move_absolute(float(pos))
                   
                    cur_pos = self.servo_control.get_position()
                    if  cur_pos >= 0 :
                         self._servo_moving = True
                    else:
                         self._servo_moving = False    
                    self.emit_step_status("servo_move", True, f"Moving to position {pos} for normal mark")
                except Exception as e:
                           error_msg = f"Servo movement failed----------ssssssssssssssss------: {str(e)}"
                           self.emit_step_status("servo_move", False, error_msg)
                           self._show_servo_popup("Servo Movement Error", error_msg, "error")
                           print(error_msg)
                           self._servo_moving = False
                           return
        except Exception as e:
                    error_msg = f"Servo movement failed: {str(e)}"
                    self.emit_step_status("servo_move", False, error_msg)
                    # self._show_servo_popup("Servo Movement Error", error_msg, "error")
                    self._servo_read_pos_for_joint = False
                    return                                     
                                   
                    # Start position verification and cutting sequence
                    #  self.parent._start_position_verification(pos, self._after_cutting_completed_ok)
    def _ReadPos_servo(self):  
        try:  
            servo_ready = self._check_servo_ready()
            if not servo_ready:
                    self.emit_step_status("servo_move", False, "Servo not ready - safety checks failed")
                    self._servo_moving = False
                    return

            if self.servo_control.is_connected and self.servo_control.is_servo_on:   
                # if self.servco_control.current_state == 1 :         
                cur_pos = self.servo_control.get_position()
                # servo_state = self.servo_control.get_state()
                # if servo_state == 0:
                servo_ready = self._check_servo_ready()
                if not servo_ready:
                    self.emit_step_status("servo_move", False, "Servo not ready - safety checks failed")
                    self._servo_moving = False
                    return
                # if  self.servo_control.reconnect_dev == False:

                #   if servo_state == 0 or servo_state  == 3 or servo_state  == 11 :
                #      error_msg = f"Servo not in ready state (current: {servo_state}) - attempting reset"
                #      self._show_servo_popup("Servo State", error_msg, "warning")
                #      self.servo_control.reconnect_dev = True
                #      self.servo_control.wait_for_connect = False
                #      try:
                #         #  self.servo_control.__init__(0,0)
                #         #  self.self.servo_control.connect()
                          
                #         #  self.servo_control.reset()
                #         #  QTimer.singleShot(2000, lambda: self._check_servo_state_after_reset())
                #          return False  # Will re-check after reset
                #      except Exception as e:
                #          error_msg = f"Failed to reset servo: {str(e)}"
                #          self._show_servo_popup("Reset Failed", error_msg, "error")
                #          return False
    
                wx_cmd, label_cfg, mes_row = self._build_wx_command(self.vin_memory)
                pos = label_cfg.get('cut_pos_black', '0') if label_cfg else '0'
                if self.new_recon != self.Last_new_recon2 and self.new_recon == True:
                    self.Last_new_recon2 = self.new_recon

                    # self.new_recon = True
                    # self.timer.stop()
                    # time.sleep(10)
                    if cur_pos < float(pos) and cur_pos > 0:
                      
                      self._servo_moving = False
                      self.new_recon = False
                    #   self.servo_control.home()
                      self._new_position_activate = False
                    #   self.new_position = float(pos) - cur_pos
                      self._current_step = 25
                      self.emit_step_status("position_verification", False, f"Position verified for new pos: {cur_pos}")
                      self.currentStepChanged.emit(self._current_step)
                      self._servo_read_pos = False
                    #   self.servo_control.reconnect_dev = False
                    #   self.store_reconnect_dev = False
                      self.read_new_pos = True
                      self.curent_setp
                      self.new_recon = False
                      self.store_reconnect_dev = False
                      return
                    # self._new_recon = False  
                # elif self.read_new_pos:
                #     if cur_pos >= self.new_position:
                #         self._servo_read_pos = True
                #         # self.store_reconnect_dev = False
                #         self.read_new_pos = False
                #         return

                if cur_pos == self.last_read_pos and  cur_pos < float(pos):
                   self._servo_moving = False
                   self.emit_step_status("position_verification", True, f"stuck in position : {cur_pos}")
                   print(f"stuck in position : {cur_pos}")
                   return      
                
                if cur_pos > 0 and  cur_pos < float(pos) and cur_pos != self.last_read_pos:
                   self.last_read_pos = cur_pos
                   self.last_read_pos_done = True
                   self.emit_step_status("position_verification", True, f"last position reading: {self.last_read_pos}")
                   print(f"last position reading: {self.last_read_pos}")
                   return         

                if cur_pos >= float(pos):
                    self.emit_step_status("position_verification", True, f"Position verified: {pos}")
                    print(f"Position verified: {pos}")
                    self._servo_read_pos = True
                    return
                else:
                    #  self.emit_step_status("position_verification", False, f"Position verification failed: expected {pos}, got {cur_pos}")
                     #self._show_servo_popup("Position Verification Error", "Position verification failed", "error")
                     self._servo_read_pos = False
                     return
            else:
                self.emit_step_status("servo_move", False, "Servo not ready - safety checks failed")
                return          
        except Exception as e:
                    error_msg = f"Servo movement failed: {str(e)}"
                    self.emit_step_status("servo_move", False, error_msg)
                    # self._show_servo_popup("Servo Movement Error", error_msg, "error")
                    self._servo_read_pos = False

                    return  
        
    def _activate_servo_for_joint(self):
        try:
            # Only move servo after marking is done
            if getattr(self, 'servo_bypass_check_mode', False):
                self.emit_step_status("servo_move", True, "Servo bypass mode active, skipping servo move.")
                self.emit_step_status("cutting", True, "Servo bypass mode active, skipping cutting.")
                # Do NOT return here; let the function continue
            else:
                
                # ✅ COMPREHENSIVE SERVO SAFETY CHECKS BEFORE MOVEMENT
                servo_ready = self._check_servo_ready()
                if not servo_ready:
                    self.emit_step_status("servo_move", False, "Servo not ready - safety checks failed")
                    self._servo_moving_for_joint = False
                    return
                servo_state = self.servo_control.get_state()
                # if servo_state == 0:

                if  self.servo_control.reconnect_dev == False:

                  if servo_state == 0 or servo_state  == 3 or servo_state  == 11 :
                     error_msg = f"Servo not in ready state (current: {servo_state}) - attempting reset"
                     self._show_servo_popup("Servo State", error_msg, "warning")
                     self.servo_control.reconnect_dev = True
                     self.servo_control.wait_for_connect = False
                     try:
                        #  self.servo_control.__init__(0,0)
                        #  self.self.servo_control.connect()
                          
                        #  self.servo_control.reset()
                        #  QTimer.singleShot(2000, lambda: self._check_servo_state_after_reset())
                         return False  # Will re-check after reset
                     except Exception as e:
                         error_msg = f"Failed to reset servo: {str(e)}"
                         self._show_servo_popup("Reset Failed", error_msg, "error")
                         return False                
                # Get position from label configuration
                # vin = self.vin_input.text().strip()
                # Use stored instance variables
                # if not hasattr(self, 'label_cfg'):
                #     self.emit_step_status("servo_move", False, "Missing WX command data")
                #     return False
                # pos = self.label_cfg.get('cut_pos_black', '0') if self.label_cfg else '0'
                pos = '900'
                
                # ✅ ENHANCED SERVO MOVEMENT WITH POSITION VERIFICATION
                try:
                    servo_state = self.servo_control.get_state()
                    if  not servo_state == 5:
                        self.servo_control.move_absolute(float(pos))
                
                    cur_pos = self.servo_control.get_position()
                    if  cur_pos >= 0 :
                         self._servo_moving_for_joint = True
                    else:
                         self._servo_moving_for_joint = False 
                    # self.servo_control.move_absolute(float(pos))
                    # self._servo_moving_for_joint = True
                    self.emit_step_status("servo_move", True, f"Moving to position {pos} for normal mark")
                except Exception as e:
                           error_msg = f"Servo movement failed: {str(e)}"
                           self.emit_step_status("servo_move", False, error_msg)
                           self._show_servo_popup("Servo Movement Error", error_msg, "error")
                           self._servo_moving_for_joint  = False
                           return
        except Exception as e:
                    error_msg = f"Servo movement failed: {str(e)}"
                    self.emit_step_status("servo_move", False, error_msg)
                    # self._show_servo_popup("Servo Movement Error", error_msg, "error")
                    # self._servo_read_pos_for_joint = False
                    return                                    
                    # Start position verification and cutting sequence
                    #  self.parent._start_position_verification(pos, self._after_cutting_completed_ok)

    def _ReadPos_servo_for_joint(self):  
        try:  
            servo_ready = self._check_servo_ready()
            if not servo_ready:
                    self.emit_step_status("servo_move", False, "Servo not ready - safety checks failed")
                    self._servo_moving_for_joint = False
                    return
            if self.servo_control.is_connected and self.servo_control.is_servo_on: 
                # if self.servco_control.current_state == 1 :           
                cur_pos = self.servo_control.get_position()
                servo_state = self.servo_control.get_state()
                # if servo_state == 0:

                if self.servo_control.reconnect_dev == False:

                  if servo_state == 0 or servo_state  == 3 or servo_state  == 11 :
                     error_msg = f"Servo not in ready state (current: {servo_state}) - attempting reset"
                     self._show_servo_popup("Servo State", error_msg, "warning")
                     self.servo_control.reconnect_dev = True
                     self.servo_control.wait_for_connect = False
                     try:
                        #  self.servo_control.__init__(0,0)
                        #  self.self.servo_control.connect()
                          
                        #  self.servo_control.reset()
                        #  QTimer.singleShot(2000, lambda: self._check_servo_state_after_reset())
                         return False  # Will re-check after reset
                     except Exception as e:
                         error_msg = f"Failed to reset servo: {str(e)}"
                         self._show_servo_popup("Reset Failed", error_msg, "error")
                         return False
            # Use stored instance variables
            # if not hasattr(self, 'wx_cmd') or not hasattr(self, 'label_cfg') or not hasattr(self, 'mes_row'):
            #     error_msg = "Missing WX command data in servo move"
            #     self.emit_step_status("servo_move", False, error_msg)
            #     self._latch_fault(error_msg)
            #     return False
                
            # pos = self.label_cfg.get('cut_pos_black', '0') if self.label_cfg else '0'
            pos = '900'
            if self.new_recon != self.Last_new_recon2 and self.new_recon == True:
                    self.Last_new_recon2 = self.new_recon

                    # self.new_recon = True
                    # self.timer.stop()
                    # time.sleep(10)
                    if cur_pos < float(pos) and cur_pos > 0:
                      
                      self._servo_moving_for_joint = False
                      self.new_recon = False
                    #   self.servo_control.home()
                      self._new_position_activate = False
                    #   self.new_position = float(pos) - cur_pos
                      self._current_step = 113
                      self.emit_step_status("position_verification", False, f"Position verified for new pos: {self.new_position}")
                      self.currentStepChanged.emit(self._current_step)
                      self._servo_read_pos_for_joint = False
                    #   self.servo_control.reconnect_dev = False
                    #   self.store_reconnect_dev = False
                      self.read_new_pos = True
                      self.curent_setp
                      self.new_recon = False
                      self.store_reconnect_dev = False
                      return         
            # if cur_pos > 0 and self.last_read_pos_done == False:
            #     self.last_read_pos = cur_pos
            #     self.last_read_pos_done = True
            
            # if cur_pos == self.last_read_pos:
            #     self._servo_moving_for_joint = False
            #     return
            if cur_pos == self.last_read_pos and  cur_pos < float(pos):
               self._servo_moving = False
               self.emit_step_status("position_verification", True, f"stuck in position : {cur_pos}")
               print(f"stuck in position : {cur_pos}")
               return      
            
            if cur_pos > 0 and  cur_pos < float(pos) and cur_pos != self.last_read_pos:
               self.last_read_pos = cur_pos
               self.last_read_pos_done = True
               self.emit_step_status("position_verification", True, f"last position reading: {self.last_read_pos}")
               print(f"last position reading: {self.last_read_pos}")
               return  
             

            if cur_pos >= float(pos):
                self.emit_step_status("position_verification", True, f"Position verified: {pos}")
                self._servo_read_pos_for_joint = True
                return
            else:
                 self.emit_step_status("position_verification", False, f"Position verification failed: expected {pos}, got {cur_pos}")
                 #self._show_servo_popup("Position Verification Error", "Position verification failed", "error")
                 self._servo_read_pos_for_joint = False
                 return
        except Exception as e:
                    error_msg = f"Servo movement failed: {str(e)}"
                    self.emit_step_status("servo_move", False, error_msg)
                    # self._show_servo_popup("Servo Movement Error", error_msg, "error")
                    self._servo_read_pos_for_joint = False
                    return   

    def _after_marking_done_for_ok(self):
            
            # --- Bin1 select coil output ---
            bin1_addr = self.tag_manager.get_address_by_description('BIN1 SELECT')
            if bin1_addr is not None:
                # Method 1: Direct hardware write
                if self.modbus_io:
                    result = self.modbus_io.write_output(bin1_addr, True)
                    print(f"[DEBUG] Auto Mode Write: BIN1 SELECT -> address {bin1_addr}, value True, result: {result}")
                
                # Method 2: Update tag manager
                self.tag_manager.set_value(bin1_addr, True)
                QTimer.singleShot(500, lambda: self._clear_bin1_selection(bin1_addr))
            else:
                self.append_status_log("Warning: BIN1 SELECT tag not found. Bin1 coil not set.")
            self.emit_step_status("bin_select", True, "Bin1 selected")
            # ✅ CLEAR VIN NUMBER AFTER BIN1 SELECTION
            # self.vin_input.clear()
            self.append_status_log("VIN number cleared after Bin1 selection")
            
            def after_cut():
                # ✅ HOME POSITION AFTER CUTTING COMPLETED
                try:
                    if self.servo_control:
                        self.servo_control.home()
                        self.append_status_log("Servo returned to home position after cutting")
                        self._show_servo_popup("Servo Home", "Servo returned to home position", "info")
                except Exception as e:
                    error_msg = f"Servo home failed after cutting: {str(e)}"
                    self.append_status_log(error_msg)
                    self._show_servo_popup("Servo Home Error", error_msg, "warning")
                
                self.emit_step_status("cutting", True, "Cutting done")
                # Store VIN data with OK status after cutting is done
                vin = self.vin_input.text().strip()
                if vin:
                    self._store_vin_to_processed_table(vin, "OK")
                # ✅ CLEAR VIN NUMBER AFTER CUTTING IS DONE
                # self.vin_input.clear()
                self.append_status_log("VIN number cleared after cutting completion")
                # ✅ FIXED: Don't set step to 1 here - let main function handle step progression
                # self._current_step = 1  # REMOVED - let main function advance steps
            
            if not self._trigger_cut(on_cut_complete=after_cut, step_name="Normal Mark"):
                return
            # ✅ FIXED: Don't set step to 1 here - let main function handle step progression
            # self._current_step = 1  # REMOVED - let main function advance steps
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
                if self.servo_control.is_connected:
                   self.servo_connecting = False
                   

                if not self.servo_control.is_connected:
                    self.append_status_log("Servo not connected - attempting connection...")
                    try:
                          if self.servo_connecting == False:
                          # Try to connect to servo
                            #  self.servo_control.connect()
                             self.servo_connecting = True


                          if self.servo_control.is_connected:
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
                if  self.servo_control.reconnect_dev == False:
                   if  self.servo_control.is_servo_on:
                       state = self.servo_control.get_state()
                       if state == 1 :  # Ready state
                           return True
                       elif state == 3 or state == 0:
                           self.servo_control.reset_error()
                        #    self.servo_control.servo_on(True)
                        #    self.servo_control.reconnect_dev = True
                        #    self.servo_control.wait_for_connect = False
                           state_name = self.servo_control.get_state_name()
   
                           self.append_status_log(f"Servo not ready - current state: {state_name} (code: {state})")
                           return False

                    
                # if servo_state == 0 or servo_state  == 3 or servo_state  == 11 :
                #      error_msg = f"Servo not in ready state (current: {servo_state}) - attempting reset"
                #      self._show_servo_popup("Servo State", error_msg, "warning")
                #      self.servo_control.reconnect_dev = True
                #      self.servo_control.wait_for_connect = False
                #      try:
                #         #  self.servo_control.__init__(0,0)
                #         #  self.self.servo_control.connect()
                          
                #         #  self.servo_control.reset()
                #         #  QTimer.singleShot(2000, lambda: self._check_servo_state_after_reset())
                #          return False  # Will re-check after reset
                #      except Exception as e:
                #          error_msg = f"Failed to reset servo: {str(e)}"
                #          self._show_servo_popup("Reset Failed", error_msg, "error")
                #          return False                       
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
                    Pass
                    self._show_servo_popup("Servo Connected", "Servo connection established", "info")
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
    
    # def _check_servo_ready_with_popups(self):
    #     """Enhanced servo ready check with popup notifications and auto-retry"""
    #     try:
    #         if not hasattr(self, 'servo_control') or not self.servo_control:
    #             error_msg = "No servo control available"
    #             self._show_servo_popup("Servo Error", error_msg, "error")
    #             return False
            
    #         # Check connection status
    #         if not self.servo_control.is_connected:
    #             error_msg = "Servo not connected - attempting to connect"
    #             self._show_servo_popup("Servo Connection", error_msg, "warning")
                
    #             try:
    #                 # self.servo_control.connect()
    #                 Pass
    #                 self._show_servo_popup("Servo Connected", "Servo connection established", "info")
    #             except Exception as e:
    #                 error_msg = f"Failed to connect servo: {str(e)}"
    #                 self._show_servo_popup("Connection Failed", error_msg, "error")
    #                 return False
            
    #         # Check servo ON status
    #         if not self.servo_control.is_servo_on:
    #             error_msg = "Servo not ON - attempting to turn ON"
    #             self._show_servo_popup("Servo Power", error_msg, "warning")
                
    #             try:
    #                 self.servo_control.servo_on(True)
    #                 self._show_servo_popup("Servo Powered", "Servo turned ON successfully", "info")
    #             except Exception as e:
    #                 error_msg = f"Failed to turn servo ON: {str(e)}"
    #                 self._show_servo_popup("Power Failed", error_msg, "error")
    #                 return False
            
    #         # Check servo state
    #         servo_state = self.servo_control.get_state()
    #         if servo_state != 1:
    #             error_msg = f"Servo not in ready state (current: {servo_state}) - attempting reset"
    #             self._show_servo_popup("Servo State", error_msg, "warning")
                
    #             try:
    #                 self.servo_control.reset()
    #                 QTimer.singleShot(2000, lambda: self._check_servo_state_after_reset())
    #                 return False  # Will re-check after reset
    #             except Exception as e:
    #                 error_msg = f"Failed to reset servo: {str(e)}"
    #                 self._show_servo_popup("Reset Failed", error_msg, "error")
    #                 return False
            
    #         # Check for any servo errors
    #         try:
    #             if hasattr(self.servo_control, 'get_error') and self.servo_control.get_error():
    #                 error_msg = "Servo has active errors - attempting to clear"
    #                 self._show_servo_popup("Servo Error", error_msg, "warning")
                    
    #                 try:
    #                     self.servo_control.clear_error()
    #                     self._show_servo_popup("Error Cleared", "Servo errors cleared successfully", "info")
    #                 except Exception as e:
    #                     error_msg = f"Failed to clear servo errors: {str(e)}"
    #                     self._show_servo_popup("Error Clear Failed", error_msg, "error")
    #                     return False
    #         except:
    #             pass  # Error checking not available
            
    #         self._show_servo_popup("Servo Ready", "All servo checks passed - ready for operation", "info")
    #         return True
                
    #     except Exception as e:
    #         error_msg = f"Servo ready check error: {str(e)}"
    #         self._show_servo_popup("Check Error", error_msg, "error")
    #         return False
    
    # def _check_servo_state_after_reset(self):
    #     """Re-check servo state after reset attempt"""
    #     try:
    #         servo_state = self.servo_control.get_state()
    #         if servo_state == 1:
    #             self._show_servo_popup("Servo Ready", "Servo reset successful - now ready", "info")
    #         else:
    #             error_msg = f"Servo reset failed - still in state {servo_state}"
    #             self._show_servo_popup("Reset Failed", error_msg, "error")
    #     except Exception as e:
    #         error_msg = f"Error checking servo state after reset: {str(e)}"
    #         self._show_servo_popup("State Check Error", error_msg, "error")

    # def _build_wx_command(self, vin):
    #     try:
    #         conn_str = get_sqlserver_conn_str()
    #         conn = pyodbc.connect(conn_str, autocommit=True)
    #         c = conn.cursor()
    #         c.execute(f"SELECT * FROM mes_data WHERE vin=? ORDER BY id DESC", (vin,))
    #         row = c.fetchone()
    #         if not row:
    #             conn.close()
    #             return "", None, None
    #         col_names = [desc[0] for desc in c.description]
    #         mes_row = dict(zip(col_names, row))
    #         model = mes_row.get('model_name', '').strip()
    #         region_code = mes_row.get('idtype_region', '').strip()
    #     except Exception as es:
    #         QMessageBox.warning(self,"wx_comand error",f"wx_comand error{es}")    
    #     try:
    #         with open('label_design_config.json', 'r') as f:
    #             label_designs = json.load(f)
    #     except Exception:
    #         label_designs = []
    #     label_cfg = next((d for d in label_designs if d.get('label_name','').strip().lower() == model.lower() and d.get('region_code','').strip().lower() == region_code.lower()), None)
    #     if not label_cfg:
    #         conn.close()
    #         return "", None, None
    #     placeholders = label_cfg.get('placeholders', [])
    #     trimmed_fields = []
    #     for f in placeholders:
    #         val = mes_row.get(f['col_name'], '')
    #         if isinstance(val, str):
    #             val = val[int(f['trim_start']):int(f['trim_end'])]
    #         trimmed_fields.append({'id': f.get('id', ''), 'value': val})
    #     job_number = str(label_cfg.get('job_number','')).zfill(4)
    #     job_str = f"WX,Job={job_number}"
    #     block_parts = []
    #     for pf in trimmed_fields:
    #         block_parts.append(f"BLK={pf['id']},CharacterString={pf['value']}")
    #     full_cmd = job_str + "," + ",".join(block_parts) + "\r"
    #     conn.close()
    #     return full_cmd, label_cfg, mes_row
    def _build_wx_command(self, vin):
        try:
            conn_str = get_sqlserver_conn_str()
            conn = pyodbc.connect(conn_str, autocommit=True)
            c = conn.cursor()

            # Search order: live MES first, then reprint, then already processed tables
            search_plan = [
                ("mes_data", "mes_data"),
                ("reprint", "reprint"),
                ("VIN_PROCESSED", "vin_processed"),
                ("FINAL_PROCESSED", "final_processed"),
            ]

            row = None
            mes_row = None
            source_key = None
            for table_name, key in search_plan:
                try:
                    c.execute(f"SELECT * FROM {table_name} WHERE vin=? ORDER BY id DESC", (vin,))
                    row = c.fetchone()
                    if row:
                        source_key = key
                        col_names = [desc[0] for desc in c.description]
                        mes_row = dict(zip(col_names, row))
                        break
                except Exception:
                    # If table not present or query fails, continue to next
                    continue

            if not mes_row:
                try:
                    conn.close()
                except Exception:
                    pass
                return "", None, None

            # Remember where this VIN came from to guide later store/move behavior
            self._cycle_source = source_key  # 'mes_data' | 'reprint' | 'vin_processed' | 'final_processed'
            # Do not attempt to move rows later if it already resides in processed tables
            self._skip_store_move = source_key in ("vin_processed", "final_processed")

            model = (mes_row.get('model_name', '') or '').strip()
            self.trim_line = str(mes_row.get('trim_line', '')).strip().upper()
            if hasattr(self, 'lblCurrentLine') and self.lblCurrentLine is not None:
                self.lblCurrentLine.setText(str(self.trim_line))
            region_code = (mes_row.get('idtype_region', '') or '').strip()
        except Exception as es:
            pass
            # QMessageBox.warning(self, "wx_comand error", f"wx_comand error{es}")    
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

    def _on_vin_text_changed_for_wx(self, _text):
        try:
            # Clear wait and try immediately on new VIN input
            self._wx_waiting_for_vin = False
            self._wx_retry_after_ms = 0
            # If we are on step 12, schedule a near-immediate retry
            if getattr(self, '_current_step', 0) == 12:
                QTimer.singleShot(0, self._update_live_status)
        except Exception:
            pass


    def _reed_poll_for_bin(self):
        self._handle_trim_line_bin_move()

    def _handle_trim_line_bin_move(self):
        """Drive bin coils based on MES trim_line without blocking other steps.
        - A2: move to center using one-shot actuation and wait flag + timeout.
        - A1: set BIN2 ON, BIN1 OFF.
        """
        self._reed_timer_for_bin.start()
        try:
            # Use stored instance variables
            if not hasattr(self, 'wx_cmd') or not hasattr(self, 'label_cfg') or not hasattr(self, 'mes_row'):
                error_msg = "Missing WX command data in trim line bin move"
                self.emit_step_status("bin_move", False, error_msg)
                self._latch_fault(error_msg)
                return
            mes_row = self.mes_row
            if mes_row is None:
                return
            self.trim_line = str(mes_row.get('trim_line', '')).strip().upper()
        except Exception as e:
            error_msg = f"Error in trim line bin move: {str(e)}"
            self.emit_step_status("bin_move", False, error_msg)
            self._latch_fault(error_msg)
            return

        # Addresses
        bin1_addr_fwd = self.tag_manager.get_address_by_description('BIN1 SELECT', 103)
        bin2_addr_rev = self.tag_manager.get_address_by_description('BIN2 SELECT', 104)

        if self.trim_line == '2':
            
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
            center_wait_timeout = 1.65

            # # Already at/near center -> ensure coils off
            # if rc and (not rl and not rr):
            #     try:
            #         if bin1_addr_fwd is not None and bool(self.tag_manager.get_value(bin1_addr_fwd)):
            #             self.modbus_io.write_output(bin1_addr_fwd, False)
            #             self.tag_manager.set_value(bin1_addr_fwd, False)
            #         if bin2_addr_rev is not None and bool(self.tag_manager.get_value(bin2_addr_rev)):
            #             self.modbus_io.write_output(bin2_addr_rev, False)
            #             self.tag_manager.set_value(bin2_addr_rev, False)
            #     except Exception:
            #         pass
            #     self._center_wait_active = False
            #     return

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
                # if (time.time() - self._center_wait_start > center_wait_timeout):
                #     try:
                #         if bin2_addr_rev is not None:
                #             self.modbus_io.write_output(bin2_addr_rev, False)
                #             self.tag_manager.set_value(bin2_addr_rev, False)
                #     except Exception:
                #         pass
                #     self._center_wait_active = False
                    # self._reed_timer_for_bin.stop()
                    # self._latch_fault("Center sensor timeoutCenter FB did not turn ON")
                    self.emit_step_status("bin_select", True, "Center sensor timeout Center FB did not turn ON")
                # if rc:
                #     try:
                #         if bin2_addr_rev is not None:
                #             self.modbus_io.write_output(bin2_addr_rev, False)
                #             self.tag_manager.set_value(bin2_addr_rev, False)
                #     except Exception:
                #         pass
                #     self._center_wait_active = False
                #     self._reed_timer_for_bin.stop()
                #     self.emit_step_status("bin_select", True, "Centered")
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
                # if (time.time() - self._center_wait_start > center_wait_timeout):
                #     try:
                #         if bin1_addr_fwd is not None:
                #             self.modbus_io.write_output(bin1_addr_fwd, False)
                #             self.tag_manager.set_value(bin1_addr_fwd, False)
                #     except Exception:
                #         pass
                #     self._center_wait_active = False
            if (time.time() - self._center_wait_start > center_wait_timeout):
            # if rc:   
                bin1_fwd_val = bool(self.tag_manager.get_value(bin1_addr_fwd)) if bin1_addr_fwd is not None else False
                bin2_rev_val = bool(self.tag_manager.get_value(bin2_addr_rev)) if bin2_addr_rev is not None else False
                bin1_fwd_val = bool(self.tag_manager.get_value(bin1_addr_fwd)) if bin1_addr_fwd is not None else False
                bin2_rev_val = bool(self.tag_manager.get_value(bin2_addr_rev)) if bin2_addr_rev is not None else False
                try:
                    if bin1_addr_fwd is not None:
                        self.modbus_io.write_output(bin1_addr_fwd, False)
                        self.tag_manager.set_value(bin1_addr_fwd, False)
                    if bin2_addr_rev is not None:
                        self.modbus_io.write_output(bin2_addr_rev, False)
                        self.tag_manager.set_value(bin2_addr_rev, False)
                        self._reed_timer_for_bin.stop()
                        # QMessageBox.information(self, 'bin center', 'bin center ok ')

                except Exception:
                    pass
                self._center_wait_active = False                    
                    # self._latch_fault("Center sensor timeout", "Center FB did not turn ON")
                # if rc:
                #     try:
                #         if bin1_addr_fwd is not None:
                #             self.modbus_io.write_output(bin1_addr_fwd, False)
                #             self.tag_manager.set_value(bin1_addr_fwd, False)
                #     except Exception:
                #         pass
                #     self._center_wait_active = False
                #     self._reed_timer_for_bin.stop()
                #     self.emit_step_status("bin_select", True, "Centered")
                return
            # if not rl and not rr  :
            #     if rc:
            #         try:
            #             if bin1_addr_fwd is not None:
            #                 self.modbus_io.write_output(bin1_addr_fwd, False)
            #                 self.tag_manager.set_value(bin1_addr_fwd, False)
            #         except Exception:
            #             pass
            #         self._center_wait_active = False
            #         self.emit_step_status("bin_select", True, "Centered")
            #         self._reed_timer_for_bin.stop()


        elif self.trim_line == '1':
            # self.airblower_on = True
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
        # QMessageBox.warning(self, "RX VALUES", f"RX response VALUE=={rx_text}")
        resp = rx_text
        # parts = rx_text.split(',')
        parts = rx_text.strip().split(',')
        if len(parts) >= 2 and parts[0].strip().upper() == 'RX' and parts[1].strip().upper() == 'OK':
            data_values = parts[2:]
            all_match = True
            # QMessageBox.warning(self, "RX VALUES", f"RX VALUE{data_values}.")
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
            laser_marking = bool(self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING', 69)))
            laser_complete = bool(self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER MARKING COMPLETE', 70)))
            laser_error = bool(self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER CONTROLLER ERROR', 43)))
            laser_warning = bool(self.tag_manager.get_value(self.tag_manager.get_address_by_description('LASER CONTROLLER WARNING', 67)))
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
            savior_settings = self.main_app.db_settings.get('savior_database', {})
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

    def _handle_buzzer_reset(self):
        """Handle buzzer reset button to stop both fault and stop buzzers"""
        try:
            # Check buzzer reset button state
            buzzer_rst_addr = self.tag_manager.get_address_by_description('BUZZER RESET', 26)
            if buzzer_rst_addr is None:
                return
                
            buzzer_rst_value = bool(self.tag_manager.get_value(buzzer_rst_addr))
            
            # Initialize previous buzzer reset state
            if not hasattr(self, '_prev_buzzer_reset'):
                self._prev_buzzer_reset = False
            
            # Rising edge detection on buzzer reset button (OFF -> ON)
            if buzzer_rst_value and not self._prev_buzzer_reset:
                # Turn off both buzzers when reset button is pressed
                try:
                    # Turn off fault buzzer (TOWER LAMP 1 BUZZER)
                    lamp1_buzzer_addr = self.tag_manager.get_address_by_description('TOWER LAMP 1 BUZZER', 149)
                    if lamp1_buzzer_addr is not None and self.modbus_io:
                        lamp1_buzzer_value = bool(self.tag_manager.get_value(lamp1_buzzer_addr))
                        if lamp1_buzzer_value:
                            self.modbus_io.write_output(lamp1_buzzer_addr, False)
                            self.tag_manager.set_value(lamp1_buzzer_addr, False)
                            self.append_status_log("Fault buzzer reset")
                    
                    # Turn off stop buzzer (TOWER LAMP 2 BUZZER)
                    lamp2_buzzer_addr = self.tag_manager.get_address_by_description('TOWER LAMP 2 BUZZER', 107)
                    if lamp2_buzzer_addr is not None and self.modbus_io:
                        lamp2_buzzer_value = bool(self.tag_manager.get_value(lamp2_buzzer_addr))
                        if lamp2_buzzer_value:
                            self.modbus_io.write_output(lamp2_buzzer_addr, False)
                            self.tag_manager.set_value(lamp2_buzzer_addr, False)
                            self.append_status_log("Stop buzzer reset")
                            
                except Exception as e:
                    self.append_status_log(f"Error resetting buzzers: {e}")
            
            # Update previous state for next cycle
            self._prev_buzzer_reset = buzzer_rst_value
            
        except Exception as e:
            self.append_status_log(f"Error in buzzer reset handling: {e}")

    def _handle_stop_condition_buzzer(self):
        """Handle STOP condition buzzer with rising edge detection"""
        try:
            # Initialize previous state tracking for STOP condition
            if not hasattr(self, '_prev_stop_state'):
                self._prev_stop_state = False
            
            # Current STOP state (when not in auto mode and all steps stopped)
            current_stop_state = True  # We're in STOP condition since this function is called
            
            # Rising edge detection: just entered STOP condition (False -> True)
            if current_stop_state and not self._prev_stop_state:
                # Generate buzzer pulse on STOP rising edge
                try:
                    lamp2_buzzer_addr = self.tag_manager.get_address_by_description('TOWER LAMP 2 BUZZER', 107)
                    if lamp2_buzzer_addr is not None and self.modbus_io:
                        self.modbus_io.write_output(lamp2_buzzer_addr, True)
                        self.tag_manager.set_value(lamp2_buzzer_addr, True)
                        self.append_status_log("STOP condition buzzer activated")
                except Exception as e:
                    self.append_status_log(f"Error activating STOP buzzer: {e}")
            
            # Update previous state
            self._prev_stop_state = current_stop_state
            
        except Exception as e:
            self.append_status_log(f"Error in STOP condition buzzer handling: {e}")

    # def _monitor_fault_conditions(self):
    #     """Monitor all fault conditions with rising edge detection for buzzer pulse generation"""
    #     try:
    #         # Define all fault conditions to monitor
    #         fault_conditions = {
    #             'ROLLER_CHANGE_MODE': {
    #                 'tag_addr': self.tag_manager.get_address_by_description('Roll Change active', 57),
    #                 'fault_when': True,  # Fault when tag is True
    #                 'message': "ROLLER Change Mode ON"
    #             },
    #             'LVDT_FAULT': {
    #                 'tag_addr': None,  # Special case - uses lvdt_ok variable
    #                 'fault_when': False,  # Fault when lvdt_ok is False
    #                 'message': "Check LVDT movement"
    #             },
    #             'Any_FAULT_Latch': {
    #                 'tag_addr': None,  # Special case - uses lvdt_ok variable
    #                 'fault_when': True,  # Fault when lvdt_ok is False
    #                 'message': "Check Fualt"
    #             },
    #             'DOOR_2_OPEN': {
    #                 'tag_addr': self.tag_manager.get_address_by_description('DOOR LOCK 2', 49),
    #                 'fault_when': False,  # Fault when door is not locked (False)
    #                 'message': "DOOR 2 is Open "
    #             },
    #             'DOOR_3_OPEN': {
    #                 'tag_addr': self.tag_manager.get_address_by_description('DOOR LOCK 3', 50),
    #                 'fault_when': False,  # Fault when door is not locked (False)
    #                 'message': "DOOR 3 is Open"
    #             },
    #             'EMERGENCY_STOP_panel': {
    #                 'tag_addr': self.tag_manager.get_address_by_description('PANEL EMERGENCY STOP', 78),
    #                 'fault_when': True,  # Fault when emergency stop is pressed (True)
    #                 'message': "Emergency stop activated"
    #             },
    #             'EMERGENCY_STOP_be': {
    #                 'tag_addr': self.tag_manager.get_address_by_description('BE EMERGENCY STOP', 77),
    #                 'fault_when': True,  # Fault when emergency stop is pressed (True)
    #                 'message': "Emergency stop activated"
    #             },
    #             'Roller_empty': {
    #                 'tag_addr': self.tag_manager.get_address_by_description('TESA TAPE DETECTION SENSOR(LR-TB200C)', 37),
    #                 'fault_when': False,  # Fault when emergency stop is pressed (True)
    #                  'message': "Emergency stop activated"
    #             },
    #             'AIR_PRESSURE': {
    #                 'tag_addr': self.tag_manager.get_address_by_description('AIR PRESSURE FAULT', 56),
    #                 'fault_when': False,  # Fault when air pressure is low (False)
    #                 'message': "Air Pressure Fault"
    #             }
    #         }
            
    #         # Get buzzer address
    #         buzzer_addr = self.tag_manager.get_address_by_description('TOWER LAMP 1 BUZZER', 106)
            
    #         # Check each fault condition
    #         for fault_name, fault_config in fault_conditions.items():
    #             try:
    #                 # Get current fault state
    #                 if fault_name == 'LVDT_FAULT':
    #                     # Special case for LVDT - use lvdt_ok variable
    #                     lvdt_ok = getattr(self, 'lvdt_ok', True)
    #                     current_fault_state = not lvdt_ok  # Fault when lvdt_ok is False
    #                 elif fault_name ==  'Any_FAULT_Latch':
    #                     any_fault_come = getattr(self, '_fault_latched', False)
    #                     current_fault_state = any_fault_come
    #                 else:
    #                     tag_addr = fault_config['tag_addr']
    #                     if tag_addr is None:
    #                         continue
                        
    #                     tag_value = bool(self.tag_manager.get_value(tag_addr))
    #                     current_fault_state = (tag_value == fault_config['fault_when']) 
                    
                         
                    
    #                 # Get previous state for rising edge detection
    #                 prev_fault_state = self._fault_prev_states.get(fault_name, False)
                    
    #                 # Rising edge detection: fault just occurred (False -> True)
    #                 if current_fault_state and not prev_fault_state:
    #                     # Generate buzzer pulse on fault rising edge (respect door bypass)
    #                     bypass_active = False
    #                     try:
    #                         if fault_name == 'DOOR_2_OPEN' and getattr(self, 'door2_bypass_check_mode', False):
    #                             bypass_active = True
    #                         elif fault_name == 'DOOR_3_OPEN' and getattr(self, 'door3_bypass_check_mode', False):
    #                             bypass_active = True
    #                     except Exception:
    #                         bypass_active = False
                        
    #                     if not bypass_active and buzzer_addr is not None and self.modbus_io:
    #                         self.modbus_io.write_output(buzzer_addr, True)
    #                         self.tag_manager.set_value(buzzer_addr, True)
    #                         self._fault_info(f"buzzerr triggered in funtion monitor : bypass State {bypass_active} and fault name = {fault_name} ")
    #                         print(f"buzzerr triggered in funtion monitor fault conditions condition bypass active{bypass_active} and fault name = {fault_name} ")
    #                     elif bypass_active:
    #                         self.append_status_log(f"Buzzer suppressed due to bypass for {fault_name}")

    #                     if not bypass_active and fault_name == 'DOOR_2_OPEN':
    #                            # Latch the fault
    #                            self._latch_fault(f"{fault_config['message']}")

    #                     elif not bypass_active and fault_name == 'DOOR_3_OPEN': 

    #                            self._latch_fault(f"{fault_config['message']}")

    #                     elif  fault_name ==  'LVDT_FAULT':
    #                         self._latch_fault(f"{fault_config['message']}")

    #                     elif  fault_name ==  'Roll Change active':

    #                         self._latch_fault(f"{fault_config['message']}")     

    #                     elif fault_name == 'PANEL EMERGENCY STOP' :
    #                         self._latch_fault(f"{fault_config['message']}")  

    #                     elif fault_name == 'BE EMERGENCY STOP' :
    #                         self._latch_fault(f"{fault_config['message']}")  

    #                     elif fault_name == 'TESA TAPE DETECTION SENSOR(LR-TB200C)' :
    #                          self._latch_fault(f"{fault_config['message']}")  



    #                     elif fault_name == 'AIR PRESSURE FAULT' :
    #                         self._latch_fault(f"{fault_config['message']}")  

                        
                        
                        
    #                     # Log the fault occurrence
    #                     self.append_status_log(f"FAULT DETECTED [{fault_name}]: {fault_config['message']}")
                    
    #                 # Update previous state for next cycle
    #                 self._fault_prev_states[fault_name] = current_fault_state
                    
    #             except Exception as e:
    #                 # Don't let individual fault monitoring break the loop
    #                 self.append_status_log(f"Error monitoring fault {fault_name}: {e}")
    #                 continue
                    
    #     except Exception as e:
    #         # Don't break the main update loop
    #         self.append_status_log(f"Error in fault monitoring: {e}")
    def _monitor_fault_conditions(self):
        """Monitor all fault conditions with rising edge detection for buzzer pulse generation"""
        try:
            # Define all fault conditions to monitor
            fault_conditions = {
                'ROLLER_CHANGE_MODE': {
                    'tag_addr': self.tag_manager.get_address_by_description('Roll Change active', 57),
                    'fault_when': True,  # Fault when tag is True
                    'message': "ROLLER Change Mode ON"
                },
                'LVDT_FAULT': {
                    'tag_addr': None,  # Special case - uses lvdt_ok variable
                    'fault_when': False,  # Fault when lvdt_ok is False
                    'message': "Check LVDT movement"
                },
                'Any_FAULT_Latch': {
                    'tag_addr': None,  # Special case - uses lvdt_ok variable
                    'fault_when': True,  # Fault when lvdt_ok is False
                    'message': "Check Fualt"
                },
                'DOOR_2_OPEN': {
                    'tag_addr': self.tag_manager.get_address_by_description('DOOR LOCK 2', 49),
                    'fault_when': False,  # Fault when door is not locked (False)
                    'message': "DOOR 2 is Open "
                },
                'DOOR_3_OPEN': {
                    'tag_addr': self.tag_manager.get_address_by_description('DOOR LOCK 3', 50),
                    'fault_when': False,  # Fault when door is not locked (False)
                    'message': "DOOR 3 is Open"
                },
                'EMERGENCY_STOP_panel': {
                    'tag_addr': self.tag_manager.get_address_by_description('PANEL EMERGENCY STOP', 109),
                    'fault_when': True,  # Fault when emergency stop is pressed (True)
                    'message': "Emergency stop activated"
                },
                'EMERGENCY_STOP_be': {
                    'tag_addr': self.tag_manager.get_address_by_description('BE EMERGENCY STOP', 107),
                    'fault_when': True,  # Fault when emergency stop is pressed (True)
                    'message': "Emergency stop activated"
                },
                'Roller_empty': {
                    'tag_addr': self.tag_manager.get_address_by_description('TESA TAPE DETECTION SENSOR(LR-TB200C)', 77),
                    'fault_when': False,  # Fault when emergency stop is pressed (True)
                     'message': "Emergency stop activated"
                },
                'AIR_PRESSURE': {
                    'tag_addr': self.tag_manager.get_address_by_description('AIR PRESSURE FAULT', 76),
                    'fault_when': False,  # Fault when air pressure is low (False)
                    'message': "Air Pressure Fault"
                }
            }
            
            # Get buzzer address
            buzzer_addr = self.tag_manager.get_address_by_description('TOWER LAMP 1 BUZZER', 149)
            
            # Check each fault condition
            for fault_name, fault_config in fault_conditions.items():
                try:
                    # Get current fault state
                    if fault_name == 'LVDT_FAULT':
                        # Special case for LVDT - use lvdt_ok variable
                        lvdt_ok = getattr(self, 'lvdt_ok', True)
                        current_fault_state = not lvdt_ok  # Fault when lvdt_ok is False
                    elif fault_name ==  'Any_FAULT_Latch':
                        any_fault_come = getattr(self, '_fault_latched', False)
                        current_fault_state = any_fault_come
                    else:
                        tag_addr = fault_config['tag_addr']
                        if tag_addr is None:
                            continue
                        
                        tag_value = bool(self.tag_manager.get_value(tag_addr))
                        current_fault_state = (tag_value == fault_config['fault_when']) 
                    
                         
                    
                    # Get previous state for rising edge detection
                    prev_fault_state = self._fault_prev_states.get(fault_name, False)
                    
                    # 3-SECOND DELAY MECHANISM
                    if current_fault_state:
                        # Fault is currently active
                        if fault_name not in self._fault_timers:
                            # Fault just started - record the start time
                            self._fault_timers[fault_name] = time.time()
                            self.append_status_log(f"Fault [{fault_name}] detected, waiting 3 seconds to confirm...")
                        else:
                            # Fault was already active - check if 3 seconds have passed
                            elapsed_time = time.time() - self._fault_timers[fault_name]
                            
                            if elapsed_time >= 3.0 and not prev_fault_state:
                                # 3 seconds have passed and we haven't triggered yet (prev_fault_state is False)
                                # Now trigger the buzzer and fault actions
                                
                                # Generate buzzer pulse on fault rising edge (respect door bypass)
                                bypass_active = False
                                try:
                                    if fault_name == 'DOOR_2_OPEN' and getattr(self, 'door2_bypass_check_mode', False):
                                        bypass_active = True
                                    elif fault_name == 'DOOR_3_OPEN' and getattr(self, 'door3_bypass_check_mode', False):
                                        bypass_active = True
                                except Exception:
                                    bypass_active = False
                                
                                if not bypass_active and buzzer_addr is not None and self.modbus_io:
                                    self.modbus_io.write_output(buzzer_addr, True)
                                    self.tag_manager.set_value(buzzer_addr, True)
                                    self._fault_info(f"buzzerr triggered in funtion monitor : bypass State {bypass_active} and fault name = {fault_name} ")
                                    print(f"buzzerr triggered in funtion monitor fault conditions condition bypass active{bypass_active} and fault name = {fault_name} ")
                                elif bypass_active:
                                    self.append_status_log(f"Buzzer suppressed due to bypass for {fault_name}")

                                if not bypass_active and fault_name == 'DOOR_2_OPEN':
                                       # Latch the fault
                                       self._latch_fault(f"{fault_config['message']}")

                                elif not bypass_active and fault_name == 'DOOR_3_OPEN': 

                                       self._latch_fault(f"{fault_config['message']}")

                                elif  fault_name ==  'LVDT_FAULT':
                                    self._latch_fault(f"{fault_config['message']}")

                                elif  fault_name ==  'Roll Change active':

                                    self._latch_fault(f"{fault_config['message']}")     

                                elif fault_name == 'PANEL EMERGENCY STOP' :
                                    self._latch_fault(f"{fault_config['message']}")  

                                elif fault_name == 'BE EMERGENCY STOP' :
                                    self._latch_fault(f"{fault_config['message']}")  

                                elif fault_name == 'TESA TAPE DETECTION SENSOR(LR-TB200C)' :
                                     self._latch_fault(f"{fault_config['message']}")  

                                elif fault_name == 'AIR PRESSURE FAULT' :
                                    self._latch_fault(f"{fault_config['message']}")  

                                # Log the fault occurrence
                                self.append_status_log(f"FAULT CONFIRMED [{fault_name}]: {fault_config['message']} (persisted for 3 seconds)")
                                
                                # Mark as triggered by setting prev_fault_state to True
                                self._fault_prev_states[fault_name] = True
                    else:
                        # Fault is not active
                        if fault_name in self._fault_timers:
                            # Fault cleared before 3 seconds - cancel the timer
                            elapsed_time = time.time() - self._fault_timers[fault_name]
                            if elapsed_time < 3.0:
                                self.append_status_log(f"Fault [{fault_name}] cleared before 3 seconds (at {elapsed_time:.1f}s) - no action taken")
                            del self._fault_timers[fault_name]
                        
                        # Update previous state to False (fault cleared)
                        self._fault_prev_states[fault_name] = False
                    
                except Exception as e:
                    # Don't let individual fault monitoring break the loop
                    self.append_status_log(f"Error monitoring fault {fault_name}: {e}")
                    continue
                    
        except Exception as e:
            # Don't break the main update loop
            self.append_status_log(f"Error in fault monitoring: {e}")

    # --- Latch Fault Logic (NEW) ---
    def _latch_fault(self, reason):
        return
        """Enhanced fault latch mechanism with closable notification popups"""
        self._fault_latched = True
        self._fault_latch_reason = reason
        self._fault_timestamp = time.time()
        
        # Stop cycle timing when fault occurs (but don't update last cycle time)
        if hasattr(self, '_cycle_start_time') and self._cycle_start_time is not None:
            self._cycle_start_time = None
            self._current_cycle_time = 0
        try:
                # for lamp_num in range(1, self.tower_lamps2.lamp_count + 1):
                # state = operation_config.get(str(lamp_num), "OFF")
                
                # Only update if state has changed
                # if self.tower_lamps2.last_lamp_states.get(lamp_num) != state:
                #     self.tower_lamps2.set_lamp_state(lamp_num, state)
        #    self.tower_lamps2.last_lamp_states[1] = "ON"
    
    
                    # if self.tower_lamps2._lamponstatus_off_timer is not None:
                    #     self.tower_lamps2._lamponstatus_off_timer.stop()
                    #     self.tower_lamps2._lamponstatus_off_timer = None
                    #     self.tower_lamps2._off_condition = 1
           stoppage_to_andon_addr = self.tag_manager.get_address_by_description('STOPPAGE ALARM TO ANDON', 141)
           stoppage_to_andon_value= bool(self.tag_manager.get_value(stoppage_to_andon_addr))  
           if not stoppage_to_andon_value:
                  self.modbus_io.write_output(stoppage_to_andon_addr, True)
                  self.tag_manager.set_value(stoppage_to_andon_addr, True)


           lamp1_buzzer_addr = self.tag_manager.get_address_by_description('TOWER LAMP 1 BUZZER', 149)
           if lamp1_buzzer_addr is not None and self.modbus_io:
               self.modbus_io.write_output(lamp1_buzzer_addr, True)
               self.tag_manager.set_value(lamp1_buzzer_addr, True)  
               print(f"buzzerr triggered in funtion _latch_fault ..Reason{_fault_latch_reason} ")

        except Exception:
            pass    

        finally:
            pass   

        try:
           info_to_andon_addr = self.tag_manager.get_address_by_description('INFO ALARM TO ANDON', 140)
           info_to_andon_value= bool(self.tag_manager.get_value(info_to_andon_addr))  
           if not info_to_andon_value:
                  self.modbus_io.write_output(info_to_andon_addr, True)
                  self.tag_manager.set_value(info_to_andon_addr, True)
        except Exception:
            pass  
               
        # ✅ CLEAR VIN NUMBER WHEN FAULT OCCURS
        if hasattr(self, 'vin_input') and self.vin_input:
            current_vin = self.vin_input.text().strip()
            if current_vin:
                # self.vin_input.clear()
                self.append_status_log(f"VIN number '{current_vin}' cleared due to fault: {reason}")
        
        # Show fault reset button and resume options
        self.fault_reset_btn.setVisible(True)
        self.resume_option_dropdown.setVisible(True)
        
        # Start blinking effect
        self.fault_blink_timer.start(500)
        
        # Log fault with timestamp
        from datetime import datetime
        timestamp = datetime.now().strftime('%H:%M:%S')
        self.append_status_log(f"FAULT info [{timestamp}]: {reason}")
        self.update_current_step_label_2(
            reason=reason,
            timestamp=timestamp,
            step=self._current_step  # Fixed variable name
        )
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
            QTimer.singleShot(2000000, lambda: self._auto_close_fault_popup(fault_dialog))
            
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
    def _fault_info(self, reason):
        return
        """Enhanced fault latch mechanism with closable notification popups"""
        # self._fault_latched = True
        self._fault_info_reason = reason
        self._fault_info_timestamp = time.time()
        try:
           info_to_andon_addr = self.tag_manager.get_address_by_description('INFO ALARM TO ANDON', 140)
           info_to_andon_value= bool(self.tag_manager.get_value(info_to_andon_addr))  
           if not info_to_andon_value:
                  self.modbus_io.write_output(info_to_andon_addr, True)
                  self.tag_manager.set_value(info_to_andon_addr, True)
        except Exception:
            pass  
        # ✅ CLEAR VIN NUMBER WHEN FAULT OCCURS
        # if hasattr(self, 'vin_input') and self.vin_input:
        #     current_vin = self.vin_input.text().strip()
        #     if current_vin:
        #         self.vin_input.clear()
                # self.append_status_log(f"VIN number '{current_vin}' cleared due to fault: {reason}")
        
        # Show fault reset button and resume options
        # self.fault_reset_btn.setVisible(True)
        # self.resume_option_dropdown.setVisible(True)
        
        # Start blinking effect
        self.fault_blink_timer.start(500)
        
        # Log fault with timestamp
        from datetime import datetime
        timestamp = datetime.now().strftime('%H:%M:%S')
        self.append_status_log(f"FAULT LATCHED [{timestamp}]: {reason}")
        
        # Show closable notification popup
        self._show_fault_info_notification_popup(reason, timestamp)
        
        # Emit fault signal for external monitoring
        if hasattr(self, 'fault_latched_signal'):
            self.fault_latched_signal.emit(reason, timestamp)
    
    def _show_fault_info_notification_popup(self, reason, timestamp):
        """Show closable fault notification popup"""
        try:
            # Create fault notification dialog
            fault__info_dialog = QDialog(self)
            fault__info_dialog.setWindowTitle("ℹ️ FAULT Information")
            fault__info_dialog.setFixedSize(400, 300)
            fault__info_dialog.setStyleSheet("""
                QDialog {
                    background-color: #ebe310;
                    border: 2px solid #ff4444;
                    border-radius: 10px;
                }
                QLabel {
                    color: #242020;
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
            fault__info_dialog.setModal(True)
            fault__info_dialog.setWindowFlags(
                Qt.Dialog | 
                Qt.WindowStaysOnTopHint | 
                Qt.CustomizeWindowHint | 
                Qt.WindowTitleHint
            )
            
            # Create layout
            layout = QVBoxLayout(fault__info_dialog)
            layout.setSpacing(15)
            layout.setContentsMargins(20, 20, 20, 20)
            
            # Fault icon and title
            title_label = QLabel("ℹ️ CRITICAL FAULT Information")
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
            # reset_btn = QPushButton("Reset Fault")
            # reset_btn.setStyleSheet("""
            #     QPushButton {
            #         background-color: #44aa44;
            #         color: white;
            #         border: none;
            #         padding: 10px 20px;
            #         border-radius: 5px;
            #         font-weight: bold;
            #         font-size: 12px;
            #     }
            #     QPushButton:hover {
            #         background-color: #55bb55;
            #     }
            #     QPushButton:pressed {
            #         background-color: #339933;
            #     }
            # """)
            # reset_btn.clicked.connect(lambda: self._handle_fault_reset_from_popup(fault_dialog))
            # button_layout.addWidget(reset_btn)
            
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
            close_btn.clicked.connect(fault__info_dialog.close)
            button_layout.addWidget(close_btn)
            
            layout.addLayout(button_layout)
            
            # Show the dialog
            fault__info_dialog.show()
            
            # Store reference to prevent garbage collection
            if not hasattr(self, '_fault_popups2'):
                self._fault_popups2 = []
            self._fault_popups2.append(fault__info_dialog)
            
            # Auto-close after 30 seconds if not manually closed
            QTimer.singleShot(3000000, lambda: self._auto_close_fault_info_popup(fault__info_dialog))
            
        except Exception as e:
            self.append_status_log(f"Error showing fault popup: {str(e)}")
    

    def _auto_close_fault_info_popup(self, popup_dialog):
        """Auto-close fault popup after timeout"""
        try:
            if popup_dialog.isVisible():
                popup_dialog.close()
                self.append_status_log("Fault popup auto-closed after 30 seconds")
                
                # Remove from popup list
                if hasattr(self, '_fault_popups') and popup_dialog in self._fault_popups2:
                    self._fault_popups2.remove(popup_dialog)
                    
        except Exception as e:
            self.append_status_log(f"Error auto-closing fault popup: {str(e)}")
  
    def buzzer_rst_input_chk(self):
        try:
           buzzer_rst_addr = self.tag_manager.get_address_by_description('BUZZER RESET', 26)
           buzzer_rst_value= bool(self.tag_manager.get_value(buzzer_rst_addr))  
 
           if buzzer_rst_value:     
                  lamp1_buzzer_addr = self.tag_manager.get_address_by_description('TOWER LAMP 1 BUZZER', 149)
                  lamp1_buzzer_value= bool(self.tag_manager.get_value(lamp1_buzzer_addr))  
                  if lamp1_buzzer_value:
                         self.modbus_io.write_output(lamp1_buzzer_addr, False)
                         self.tag_manager.set_value(lamp1_buzzer_addr, False) 
        except Exception:
            pass  

    def _reset_fault_latch(self):
        self._fault_latched = False
        self._fault_latch_reason = ""
        self.fault_reset_btn.setVisible(False)
        self.resume_option_dropdown.setVisible(False)
        self.append_status_log("FAULT LATCH CLEARED by operator.")
        try:
           lamp1_buzzer_addr = self.tag_manager.get_address_by_description('TOWER LAMP 1 BUZZER', 149)
           lamp1_buzzer_value= bool(self.tag_manager.get_value(lamp1_buzzer_addr))  
           if lamp1_buzzer_value and self._last_butter_rst_input:
                  self.modbus_io.write_output(lamp1_buzzer_addr, False)
                  self.tag_manager.set_value(lamp1_buzzer_addr, False)
        except Exception:
            pass  

        try:
           stoppage_to_andon_addr = self.tag_manager.get_address_by_description('STOPPAGE ALARM TO ANDON', 141)
           stoppage_to_andon_value= bool(self.tag_manager.get_value(stoppage_to_andon_addr))  
           if stoppage_to_andon_value:
                  self.modbus_io.write_output(stoppage_to_andon_addr, False)
                  self.tag_manager.set_value(stoppage_to_andon_addr, False)


        #    self.tower_lamps2.last_lamp_states[1] = "ON"
    
    


           lamp1_red_addr = self.tag_manager.get_address_by_description('TOWER LAMP 1 RED', 144)
           if lamp1_red_addr is not None and self.modbus_io:
               self.modbus_io.write_output(lamp1_red_addr, False)
               self.tag_manager.set_value(lamp1_red_addr, False)  
        except Exception:
            pass  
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

    def on_fault_reset_clicked(self):
        """Unified handler for Fault Reset button. Performs all reset actions and handles authentication/latch logic."""
        # If authentication is required, show dialog
        if hasattr(self, 'require_fault_reset_auth') and self.require_fault_reset_auth:
            self._show_fault_reset_auth_dialog()
            return
        
        self._perform_fault_reset_actions()

    def update_current_step_label(self, step):
        self.current_step_label.setText(f"Current Step: {step}")
        try:
           pass
            # log_event('VINMarking', 'STEP', f'Moved to step {step}')
        except Exception:
            pass

    # --- Servo Monitor Methods ---
    


# --- Servo Monitor Tab --- #
    def _clear_bin1_selection(self, bin1_addr):
        """Clear BIN1 SELECT tag"""
        if self.modbus_io:
            self.modbus_io.write_output(bin1_addr, False)
        self.tag_manager.set_value(bin1_addr, False)
    
    def _clear_bin2_selection(self, bin2_addr):
        """Clear BIN2 SELECT tag"""
        if self.modbus_io:
            self.modbus_io.write_output(bin2_addr, False)
        self.tag_manager.set_value(bin2_addr, False)
    
    def _show_servo_popup(self, title, message, popup_type="info"):
        """Show servo-related popup in left bottom corner"""
        try:
            # Add to queue
            if not hasattr(self, 'servo_popup_queue'):
                self.servo_popup_queue = []
            if not hasattr(self, 'servo_popup_active'):
                self.servo_popup_active = False
                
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
        if not hasattr(self, 'servo_popup_queue') or not self.servo_popup_queue or self.servo_popup_active:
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
        
        # Layout
        layout = QVBoxLayout(popup)
        
        # Title
        title_label = QLabel(popup_data['title'])
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet("font-size: 14px; font-weight: bold; margin-bottom: 10px;")
        layout.addWidget(title_label)
        
        # Message
        message_label = QLabel(popup_data['message'])
        message_label.setWordWrap(True)
        message_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(message_label)
        
        # Close button
        close_btn = QPushButton("OK")
        close_btn.clicked.connect(lambda: self._close_servo_popup(popup))
        layout.addWidget(close_btn)
        
        # Auto-close timer
        timer = QTimer(popup)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._close_servo_popup(popup))
        timer.start(3000)  # Auto-close after 3 seconds
        
        # Show popup
        popup.show()
        
    def _close_servo_popup(self, popup):
        """Close servo popup and show next one"""
        popup.close()
        popup.deleteLater()
        self.servo_popup_active = False
        
        # Show next popup if available
        QTimer.singleShot(500, self._show_next_servo_popup)

    def connect_servo_tab_signals(self, servo_tab):
        """Connect to existing centralized ServoStatusManager"""
        try:
            # Get access to the centralized servo status manager from parent
            if hasattr(self.parent(), 'servo_status_manager'):
                # Subscribe to the centralized servo status manager (same as _update_home_lamp uses)
                self.parent().servo_status_manager.add_subscriber(self._on_servo_status_updated)
                self.append_status_log("Manual marking panel connected to centralized ServoStatusManager")
            else:
                self.append_status_log("Warning: Centralized ServoStatusManager not available")
        except Exception as e:
            self.append_status_log(f"Error connecting to centralized ServoStatusManager: {e}")

    def _on_servo_status_updated(self, status_dict):
        """Handle servo status updates from centralized ServoStatusManager"""
        try:
            # Update UI elements based on centralized status (same data as _update_home_lamp uses)
            self._update_servo_status_display(status_dict)
            
        except Exception as e:
            self.append_status_log(f"Error handling servo status update: {e}")

    def _update_servo_status_display(self, status_dict):
        """Update servo status display using centralized status data"""
        try:
            # Update UI elements based on centralized status
            # This uses the same status data as _update_home_lamp and _check_servo_tags
            
            # Example: Update servo status indicators if they exist
            if hasattr(self, 'servo_status_label'):
                connected = status_dict.get('connected', False)
                servo_on = status_dict.get('servo_on', False)
                position = status_dict.get('position', 0.0)
                state_name = status_dict.get('state_name', 'Unknown')
                
                status_text = f"Servo: {'Connected' if connected else 'Disconnected'}"
                if connected:
                    status_text += f" | {'ON' if servo_on else 'OFF'}"
                    status_text += f" | Pos: {position:.2f}"
                    status_text += f" | State: {state_name}"
                
                self.servo_status_label.setText(status_text)
            
        except Exception as e:
            self.append_status_log(f"Error updating servo status display: {e}")

    def get_servo_status_for_manual_marking(self):
        """Get current servo status from centralized ServoStatusManager"""
        try:
            # Get status from centralized servo status manager (same as _update_home_lamp uses)
            if hasattr(self.parent(), 'servo_status_manager'):
                return self.parent().servo_status_manager.get_status()
            else:
                self.append_status_log("Warning: Centralized ServoStatusManager not available")
                return {}
        except Exception as e:
            self.append_status_log(f"Error getting servo status: {e}")
            return {}

    def _load_checkbox_config(self):
        """Load checkbox states from JSON configuration file"""
        import json
        import os
        
        config_file = 'checkbox_config.json'
        try:
            if os.path.exists(config_file):
                with open(config_file, 'r') as f:
                    loaded_states = json.load(f)
                
                # Update checkbox states with loaded values
                for checkbox_id, state in loaded_states.items():
                    if checkbox_id in self.checkbox_states:
                        self.checkbox_states[checkbox_id] = state
                        
                print(f"[INFO] Checkbox configuration loaded from {config_file}")
            else:
                print(f"[INFO] No existing configuration file found, using defaults")
                
        except Exception as e:
            print(f"[ERROR] Failed to load checkbox configuration: {e}")

    def _create_checkbox_properties(self):
        """Create properties for backward compatibility with existing code that references checkbox modes"""
        # Create mode properties based on checkbox states
        for checkbox_id, default_value in self.checkbox_states.items():
            mode_name = checkbox_id.replace('_check', '_check_mode')
            if not mode_name.endswith('_mode'):
                mode_name += '_mode'
            setattr(self, mode_name, default_value)
        
        # Special mappings for specific properties used in the code (using JSON values as defaults)
        self.retentive_mode = self.checkbox_states.get('retentive_checkbox', True)  # JSON: true
        self.camera_bypass_check_mode = self.checkbox_states.get('Camera_bypass_check', False)  # JSON: false
        self.require_fault_reset_auth = self.checkbox_states.get('fault_reset_auth_check', False)  # JSON: false
        self.servo_bypass_check_mode = self.checkbox_states.get('servo_bypass_check', True)  # JSON: true
        self.label_present_bypass_check_mode = self.checkbox_states.get('label_present_bypass_check', False)  # JSON: false
        self.latch_on_fault_checkbox = self.checkbox_states.get('latch_on_fault_checkbox', True)  # JSON: true
        self.color_sensor_bypass_check_mode = self.checkbox_states.get('color_sensor_bypass_check', False)  # JSON: false
        self.job_bypass_check_mode = self.checkbox_states.get('job_bypass_check', False)  # JSON: false
        self.interlocks_bypass_check_mode = self.checkbox_states.get('interlocks_bypass_check', True)  # JSON: true
        self.tesa_tape_bypass_check_mode = self.checkbox_states.get('tesa_tape_bypass_check', True)  # JSON: true
        self.laser_ready_bypass_check_mode = self.checkbox_states.get('laser_ready_bypass_check', True)  # JSON: true
        self.laser_error_bypass_check_mode = self.checkbox_states.get('laser_error_bypass_check', True)  # JSON: true
        self.servo_ready_bypass_check_mode = self.checkbox_states.get('servo_ready_bypass_check', True)  # JSON: true
        self.laser_marking_bypass_check_mode = self.checkbox_states.get('laser_marking_bypass_check', False)  # JSON: false
        self.door1_bypass_check_mode = self.checkbox_states.get('door1_bypass_check', True)  # JSON: true
        self.door2_bypass_check_mode = self.checkbox_states.get('door2_bypass_check', True)  # JSON: true
        self.door3_bypass_check_mode = self.checkbox_states.get('door3_bypass_check', True)  # JSON: true
        self.lvdt_bypass_check_mode = self.checkbox_states.get('lvdt_bypass_check', True)  # JSON: true

    def update_checkbox_states(self, new_states):
        """Update checkbox states from external signal (from checkbox config tab)"""
        try:
            self.checkbox_states.update(new_states)
            
            # Update all mode properties
            for checkbox_id, value in new_states.items():
                mode_name = checkbox_id.replace('_check', '_check_mode')
                if not mode_name.endswith('_mode'):
                    mode_name += '_mode'
                setattr(self, mode_name, value)
            
            # Update special mappings
            self.retentive_mode = new_states.get('retentive_checkbox', self.retentive_mode)
            self.camera_bypass_check_mode = new_states.get('Camera_bypass_check', self.camera_bypass_check_mode)
            self.require_fault_reset_auth = new_states.get('fault_reset_auth_check', self.require_fault_reset_auth)
            self.servo_bypass_check_mode = new_states.get('servo_bypass_check', self.servo_bypass_check_mode)
            self.label_present_bypass_check_mode = new_states.get('label_present_bypass_check', self.label_present_bypass_check_mode)
            self.latch_on_fault_checkbox = new_states.get('latch_on_fault_checkbox', self.latch_on_fault_checkbox)
            self.color_sensor_bypass_check_mode = new_states.get('color_sensor_bypass_check', self.color_sensor_bypass_check_mode)
            self.job_bypass_check_mode = new_states.get('job_bypass_check', self.job_bypass_check_mode)
            self.interlocks_bypass_check_mode = new_states.get('interlocks_bypass_check', self.interlocks_bypass_check_mode)
            self.tesa_tape_bypass_check_mode = new_states.get('tesa_tape_bypass_check', self.tesa_tape_bypass_check_mode)
            self.laser_ready_bypass_check_mode = new_states.get('laser_ready_bypass_check', self.laser_ready_bypass_check_mode)
            self.laser_error_bypass_check_mode = new_states.get('laser_error_bypass_check', self.laser_error_bypass_check_mode)
            self.servo_ready_bypass_check_mode = new_states.get('servo_ready_bypass_check', self.servo_ready_bypass_check_mode)
            self.laser_marking_bypass_check_mode = new_states.get('laser_marking_bypass_check', self.laser_marking_bypass_check_mode)
            self.door1_bypass_check_mode = new_states.get('door1_bypass_check', self.door1_bypass_check_mode)
            self.door2_bypass_check_mode = new_states.get('door2_bypass_check', self.door2_bypass_check_mode)
            self.door3_bypass_check_mode = new_states.get('door3_bypass_check', self.door3_bypass_check_mode)
            self.lvdt_bypass_check_mode = new_states.get('lvdt_bypass_check', self.lvdt_bypass_check_mode) 
            
            print(f"[INFO] Updated checkbox states in VINMarkingLivePanel")
            
        except Exception as e:
            print(f"[ERROR] Failed to update checkbox states: {e}")


class ServoMonitorTabQt(QWidget):
    """Dedicated servo monitor tab for real-time servo status monitoring"""
    
    def __init__(self, servo_status_manager=None, tag_manager=None, servo_control=None, modbus_io=None, parent=None,modbus_poller = None):
        super().__init__(parent)
        self.servo_status_manager = servo_status_manager
        self.tag_manager = tag_manager
        self.servo_control = servo_control
        self.modbus_io = modbus_io
        self.current_position = 0.0 
        self.setWindowTitle("Servo Monitor")
        self.modbus_poller = modbus_poller
        
        # Subscribe to central servo status updates if manager is provided
        if self.servo_status_manager:
            self.servo_status_manager.add_subscriber(self._on_servo_status_update)
        
        # Initialize servo status cache
        self.servo_status_cache = {
            'connected': False,
            'servo_on': False,
            'position': 0.0,
            'velocity': 0.0,
            'state': 0,
            'state_name': 'Unknown',
            'error_status': False,
            'error_message': 'None'
        }
        
        self.init_ui()
        
        # Start servo status update timer (only if no central manager)
        if not self.servo_status_manager:
            self.servo_status_timer = QTimer(self)
            self.servo_status_timer.timeout.connect(self._update_servo_status)
            self.servo_status_timer.start(500)  # Update every 500ms
        else:
            # Use central manager instead of individual timer
            self.servo_status_timer = None

        self.update_home_lamp_timer = QTimer(self)
        self.update_home_lamp_timer.timeout.connect(self._update_home_lamp)
        self.update_home_lamp_timer.start(500)  # Update every 500ms

        self.refresh_Servo_status_man = QTimer(self)
        self.refresh_Servo_status_man.timeout.connect(self._refresh_servo_status)
        self.refresh_Servo_status_man.start(5000)  # Update every 500ms   

        self._clear_log_timer = QTimer(self)
        self._clear_log_timer.timeout.connect(self._clear_log)
        self._clear_log_timer.start(10000)  # Update every 500ms  

    def _on_servo_status_update(self, status):
        """Callback for central servo status updates"""
        try:
            # Update servo status cache with central status
            self.servo_status_cache.update(status)
            
            # Update UI elements
            self._update_connection_status(status['connected'])
            self._update_servo_on_status(status['servo_on'])
            self._update_position_display(status['position'])
            self._update_velocity_display(status['velocity'])
            self._update_state_display(status['state'], status['state_name'])
            self._update_error_display(status['error_status'], status['error_message'])
            
        except Exception as e:
            print(f"Error in servo status update callback: {e}")
    
    def _update_connection_status(self, connected):
        """Update connection status display"""
        if hasattr(self, 'connection_status_label'):
            if connected:
                self.connection_status_label.setText("Connected")
                self.connection_status_label.setStyleSheet("color: green; font-weight: bold;")
            else:
                self.connection_status_label.setText("Disconnected")
                self.connection_status_label.setStyleSheet("color: red; font-weight: bold;")
    
    def _update_servo_on_status(self, servo_on):
        """Update servo on/off status display"""
        if hasattr(self, 'servo_on_status_label'):
            if servo_on:
                self.servo_on_status_label.setText("Servo ON")
                self.servo_on_status_label.setStyleSheet("color: green; font-weight: bold;")
            else:
                self.servo_on_status_label.setText("Servo OFF")
                self.servo_on_status_label.setStyleSheet("color: red; font-weight: bold;")
    
    def _update_position_display(self, position):
        """Update position display"""
        if hasattr(self, 'position_label'):
            self.position_label.setText(f"Position: {position:.2f}")
    
    def _update_velocity_display(self, velocity):
        """Update velocity display"""
        if hasattr(self, 'velocity_label'):
            self.velocity_label.setText(f"Velocity: {velocity:.2f}")
    
    def _update_state_display(self, state, state_name):
        """Update state display"""
        if hasattr(self, 'state_label'):
            self.state_label.setText(f"State: {state_name} ({state})")
    
    def _update_error_display(self, error_status, error_message):
        """Update error display"""
        if hasattr(self, 'error_label'):
            if error_status:
                self.error_label.setText(f"Error: {error_message}")
                self.error_label.setStyleSheet("color: red; font-weight: bold;")
            else:
                self.error_label.setText("No Errors")
                self.error_label.setStyleSheet("color: green; font-weight: bold;")

    def init_ui(self):
        """Initialize the servo monitor UI"""
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)
        
        # Title
        title_label = QLabel("Servo Status Monitor")
        title_label.setStyleSheet("font-size: 18px; font-weight: bold; color: #fff; padding: 10px; background: #333; border-radius: 5px;")
        title_label.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(title_label)
        
        # Status indicators grid
        status_group = QGroupBox("Real-time Status")
        status_group.setStyleSheet("QGroupBox { font-weight: bold; color: #ccc; }")
        status_layout = QGridLayout(status_group)
        
        # Connection status
        conn_label = QLabel("Connection:")
        conn_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.servo_conn_status = QLabel("Unknown")
        self.servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: orange; background: #222; padding: 4px; border-radius: 3px;")
        status_layout.addWidget(conn_label, 0, 0)
        status_layout.addWidget(self.servo_conn_status, 0, 1)
        
        # Servo ON/OFF status
        servo_on_label = QLabel("Servo ON:")
        servo_on_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.servo_on_status = QLabel("Unknown")
        self.servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: orange; background: #222; padding: 4px; border-radius: 3px;")
        status_layout.addWidget(servo_on_label, 0, 2)
        status_layout.addWidget(self.servo_on_status, 0, 3)
        
        # Servo state
        state_label = QLabel("State:")
        state_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.servo_state_status = QLabel("Unknown")
        self.servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: orange; background: #222; padding: 4px; border-radius: 3px;")
        status_layout.addWidget(state_label, 1, 0)
        status_layout.addWidget(self.servo_state_status, 1, 1)
        
        # Position display
        pos_label = QLabel("Position:")
        pos_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.servo_position_status = QLabel("0.00")
        self.servo_position_status.setStyleSheet("font-size: 14px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
        status_layout.addWidget(pos_label, 1, 2)
        status_layout.addWidget(self.servo_position_status, 1, 3)
        
        # Velocity display
        vel_label = QLabel("Velocity:")
        vel_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.servo_velocity_status = QLabel("0.00")
        self.servo_velocity_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
        status_layout.addWidget(vel_label, 2, 0)
        status_layout.addWidget(self.servo_velocity_status, 2, 1)
        
        # Error status
        error_label = QLabel("Error:")
        error_label.setStyleSheet("font-weight: bold; color: #ccc;")
        self.servo_error_status = QLabel("None")
        self.servo_error_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
        status_layout.addWidget(error_label, 2, 2)
        status_layout.addWidget(self.servo_error_status, 2, 3)
        
        # Auto-retry checkbox
        self.auto_retry_checkbox = QCheckBox("Auto-retry Connection")
        self.auto_retry_checkbox.setStyleSheet("color: #ccc; font-weight: bold;")
        self.auto_retry_checkbox.stateChanged.connect(self._on_auto_retry_changed)
        status_layout.addWidget(self.auto_retry_checkbox, 3, 0, 1, 2)
        
        main_layout.addWidget(status_group)
        
        # Control buttons
        button_layout = QHBoxLayout()
        
        # Refresh button
        refresh_btn = QPushButton("Refresh Status")
        refresh_btn.setStyleSheet("background: #0090ff; color: white; font-weight: bold; padding: 8px; border-radius: 4px;")
        refresh_btn.clicked.connect(self._refresh_servo_status)
        button_layout.addWidget(refresh_btn)
        
        # Clear button
        clear_btn = QPushButton("Clear Log")
        clear_btn.setStyleSheet("background: #666; color: white; font-weight: bold; padding: 8px; border-radius: 4px;")
        clear_btn.clicked.connect(self._clear_log)
        button_layout.addWidget(clear_btn)
        
        button_layout.addStretch()
        main_layout.addLayout(button_layout)
        
        # Status log
        log_group = QGroupBox("Status Log")
        log_group.setStyleSheet("QGroupBox { font-weight: bold; color: #ccc; }")
        log_layout = QVBoxLayout(log_group)
        
        self.status_log = QTextEdit()
        self.status_log.setReadOnly(True)
        self.status_log.setMaximumHeight(200)
        self.status_log.setStyleSheet("background: #1a1a1a; color: #ccc; font-family: monospace; font-size: 10px;")
        log_layout.addWidget(self.status_log)
        
        main_layout.addWidget(log_group)
        
        # Add stretch to push everything to the top
        main_layout.addStretch()

    def connect_servo_tab_signals(self, servo_tab):
        """Connect to servo control tab signals for status updates"""
        try:
            if servo_tab and hasattr(servo_tab, 'servo_status_updated'):
                servo_tab.servo_status_updated.connect(self._on_servo_status_updated)
                self.log_message("Servo monitor connected to servo tab signals")
            else:
                self.log_message("Warning: Servo tab not available for signal connection")
        except Exception as e:
            self.log_message(f"Error connecting to servo tab signals: {e}")

    def _on_servo_status_updated(self, status_dict):
        """Handle servo status updates from servo control tab"""
        try:
            # Update internal status cache
            self.servo_status_cache.update(status_dict)
            
            # Trigger UI update
            self._update_servo_status()
        except Exception as e:
            self.log_message(f"Error handling servo status update: {e}")

    def _update_home_lamp(self):
        health = self.modbus_poller.get_polling_health()
        if health:
            self.modbus_health = health.get('ok')
            if not health.get('ok'):
                return
        # Check if LAMP TEST is active - if so, don't interfere with manual mode lamp control
        lamponstatus_addr = self.get_address_by_description('LAMP TEST')
        lamponstatus = bool(self.tag_manager.get_value(lamponstatus_addr)) if lamponstatus_addr is not None else False
        
        if lamponstatus:
            # LAMP TEST has priority - don't interfere with manual mode lamp control
            return
        
        # Get addresses from tag manager
        cutter_up_addr = self.tag_manager.get_address_by_description('CUTTER UP REED SW', 74)
        cutter_dn_addr = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 75)

        STACKER_DOWN_REED_SW = self.tag_manager.get_address_by_description('BIN CYL REV RS', 72)
        STACKER_SERVO_HOME_SENSOR = self.tag_manager.get_address_by_description('STACKER SERVO HOME SENSOR', 86)
        ID_LABEL_SERVO_HOME_SENSOR = self.tag_manager.get_address_by_description('SERVO_1_HOME_SENSOR', 84)

        DRLCK1 = self.tag_manager.get_address_by_description('DOOR LOCK 1', 55)
        DRLCK2 = self.tag_manager.get_address_by_description('DOOR LOCK 2', 56)
        DRLCK3 = self.tag_manager.get_address_by_description('DOOR LOCK 3', 57)

        home_lamp_addr = self.tag_manager.get_address_by_description('HOME POSITION OUT', 100)
        home_lamp_addr1 = self.tag_manager.get_address_by_description('HOME POSITION PB LAMP', 97)
        home_red_lamp_addr1 = self.tag_manager.get_address_by_description('HOME POSITION NOT OK', 104)
    
        # Read current cylinder states
        cutter_dn_value = bool(self.tag_manager.get_value(cutter_dn_addr))
        cutter_up_value = bool(self.tag_manager.get_value(cutter_up_addr))

        STACKER_DOWN_REED_SW_value = bool(self.tag_manager.get_value(STACKER_DOWN_REED_SW))
        STACKER_SERVO_HOME_SENSOR_value = bool(self.tag_manager.get_value(STACKER_SERVO_HOME_SENSOR))
        ID_LABEL_SERVO_HOME_SENSOR_value = bool(self.tag_manager.get_value(ID_LABEL_SERVO_HOME_SENSOR))
        # GAURD1_value = bool(self.tag_manager.get_value(GAURD1))
        DRLCK1_value = bool(self.tag_manager.get_value(DRLCK1))
        DRLCK2_value = bool(self.tag_manager.get_value(DRLCK2))
        DRLCK3_value = bool(self.tag_manager.get_value(DRLCK3))
    
        # Get current position from cached value (reduces hardware calls)
        current_position = 0.0  # Default value
        if self.servo_control and hasattr(self.servo_control, 'current_position'):
            try:
                if self.servo_control.is_connected and self.servo_control.is_servo_on:
                    current_position = float(self.servo_control.get_position())
            except Exception as e:
                self.log_message(f"Error getting cached servo position: {e}")
                current_position = 0.0  # Fallback to default
        print(f"[SERVO POS VALUE DEBUS]{current_position}")
        # Determine if home lamp should be on
        home_conditions_met = (
            current_position == 0.00 and
            not cutter_dn_value and
            cutter_up_value and
            STACKER_DOWN_REED_SW_value and
            STACKER_SERVO_HOME_SENSOR_value and
            ID_LABEL_SERVO_HOME_SENSOR_value
            # GAURD1_value and
            # DRLCK2_value and 
            # DRLCK3_value
        )
        
        if home_conditions_met:
            print(f"[cuter up dn value ]{cutter_dn_value,cutter_up_value}")
            self.modbus_io.write_output(home_lamp_addr, True)
            self.modbus_io.write_output(home_lamp_addr1, True)
                        
            self.modbus_io.write_output(home_red_lamp_addr1, False)
        else:
            self.modbus_io.write_output(home_lamp_addr, False)
            self.modbus_io.write_output(home_lamp_addr1, False)
            self.modbus_io.write_output(home_red_lamp_addr1, True)
            
            # Show warning popup if not in home position (but only occasionally to avoid spam)
            if not hasattr(self, '_last_home_warning_time'):
                self._last_home_warning_time = 0
            
            current_time = time.time()
            if current_time - self._last_home_warning_time > 30:  # Show warning every 30 seconds
                self._last_home_warning_time = current_time
                
                # Check which conditions are not met
                issues = []
                if current_position != 0.00:
                    issues.append(f"Servo position: {current_position:.2f} (should be 0.00)")
                if cutter_dn_value:
                    issues.append("Cutter down")
                # if not cutter_up_value:
                #     issues.append("Cutter not up")
                # if not GAURD1_value:
                #     issues.append("Guard not closed")
                # if not DRLCK1_value:
                #     issues.append("Door lock 1 not engaged")
                # if not DRLCK2_value:
                #     issues.append("Door lock 2 not engaged")
                # if not DRLCK3_value:
                #     issues.append("Door lock 3 not engaged")
                
                if issues:
                    issue_text = ", ".join(issues[:3])  # Show first 3 issues
                    if len(issues) > 3:
                        issue_text += f" and {len(issues) - 3} more"
                    
                    # Show popup notification
                    if hasattr(self.parent, '_show_servo_popup'):
                        self.parent._show_servo_popup(
                            "Not in Home Position", 
                            f"Home position conditions not met: {issue_text}", 
                            "warning"
                        )
         

            
    def _update_servo_status(self):
        """Update servo status display in real-time with enhanced error handling"""
        try:
            # Get fresh status from servo control
            if hasattr(self, 'servo_control') and self.servo_control:
                try:
                    # Update cache with fresh data
                    self.servo_status_cache.update({
                        'connected': getattr(self.servo_control, 'is_connected', False),
                        'servo_on': getattr(self.servo_control, 'is_servo_on', False),
                        'position': getattr(self.servo_control, 'current_position', 0.0),
                        'velocity': getattr(self.servo_control, 'current_velocity', 0.0),
                        'state': getattr(self.servo_control, 'current_state', 0),
                        'state_name': getattr(self.servo_control, 'get_state_name', lambda: 'Unknown')(),
                        'error_status': getattr(self.servo_control, 'get_error_status', lambda: False)(),
                        'error_message': getattr(self.servo_control, 'get_last_error', lambda: 'None')()
                    })
                except Exception as e:
                    self.log_message(f"Error reading servo status: {e}")
                    # Keep existing cache data if read fails
            
            # Use cached status data
            status = self.servo_status_cache
            
            # Update connection status
            if status['connected']:
                self.servo_conn_status.setText("Connected")
                self.servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.servo_conn_status.setText("Disconnected")
                self.servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")

            # Update servo ON/OFF status
            if status['servo_on']:
                self.servo_on_status.setText("ON")
                self.servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.servo_on_status.setText("OFF")
                self.servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")

            # Update servo state
            state_text = "Ready" if status['state'] == 1 else "Not Ready" if status['state'] == 0 else f"State {status['state']}"
            if status['state'] == 1:
                self.servo_state_status.setText(state_text)
                self.servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.servo_state_status.setText(state_text)
                self.servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")

            # Update position
            self.servo_position_status.setText(f"{status['position']:.2f}")
            self.servo_position_status.setStyleSheet("font-size: 14px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")
            
            # Update velocity
            self.servo_velocity_status.setText(f"{status['velocity']:.2f}")
            self.servo_velocity_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")

            # Update error status
            if status['error_status']:
                self.servo_error_status.setText("Error")
                self.servo_error_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            else:
                self.servo_error_status.setText("None")
                self.servo_error_status.setStyleSheet("font-size: 12px; font-weight: bold; color: #0c0; background: #222; padding: 4px; border-radius: 3px;")

        except Exception as e:
            self.log_message(f"Error updating servo status display: {e}")
            # Set all status to error state
            self.servo_conn_status.setText("Error")
            self.servo_conn_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.servo_on_status.setText("Error")
            self.servo_on_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.servo_state_status.setText("Error")
            self.servo_state_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.servo_position_status.setText("Error")
            self.servo_position_status.setStyleSheet("font-size: 14px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.servo_velocity_status.setText("Error")
            self.servo_velocity_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
            self.servo_error_status.setText("Error")
            self.servo_velocity_status.setStyleSheet("font-size: 12px; font-weight: bold; color: red; background: #222; padding: 4px; border-radius: 3px;")
    
    def _on_auto_retry_changed(self, state):
        """Handle auto-retry checkbox state change"""
        try:
            auto_retry_enabled = bool(state)
            
            # Update the main window's auto-retry setting
            if hasattr(self, 'parent') and self.parent:
                self.parent.servo_auto_retry_enabled = auto_retry_enabled
            
            # Log the change
            status = "enabled" if auto_retry_enabled else "disabled"
            self.log_message(f"Servo auto-retry {status}")
            
            # Show popup notification
            if hasattr(self.parent, '_show_servo_popup'):
                if auto_retry_enabled:
                    self.parent._show_servo_popup("Auto-retry Enabled", "Servo connection auto-retry is now enabled", "info")
                else:
                    self.parent._show_servo_popup("Auto-retry Disabled", "Servo connection auto-retry is now disabled", "warning")
                    
        except Exception as e:
            self.log_message(f"Error handling auto-retry change: {e}")

    def _refresh_servo_status(self):
        """Manual refresh of servo status"""
        self._update_servo_status()
        self.log_message("Servo status refreshed manually")

    def _clear_log(self):
        """Clear the status log"""
        self.status_log.clear()
        self.log_message("Log cleared")

    def log_message(self, message):
        """Add a message to the status log"""
        from datetime import datetime
        timestamp = datetime.now().strftime('%H:%M:%S')
        self.status_log.append(f"[{timestamp}] {message}")

    def get_servo_status(self):
        """Get current servo status for external use"""
        try:
            # Return cached status if available
            if hasattr(self, 'servo_status_cache'):
                return self.servo_status_cache.copy()
            
            # Fallback to direct servo controller calls
            if hasattr(self, 'servo_control') and self.servo_control:
                return {
                    'connected': getattr(self.servo_control, 'is_connected', False),
                    'servo_on': getattr(self.servo_control, 'is_servo_on', False),
                    'position': getattr(self.servo_control, 'get_position', lambda: 0.0)(),
                    'velocity': getattr(self.servo_control, 'get_velocity', lambda: 0.0)(),
                    'state': getattr(self.servo_control, 'get_state', lambda: 0)(),
                    'state_name': getattr(self.servo_control, 'get_state_name', lambda: 'Unknown')(),
                    'error_status': getattr(self.servo_control, 'get_error_status', lambda: False)(),
                    'error_message': getattr(self.servo_control, 'get_last_error', lambda: 'None')()
                }
            
            return None
        except Exception as e:
            self.log_message(f"Error getting servo status: {e}")
            return None
    
    def get_address_by_description(self, description, fallback_address=None):
        """
        Get tag address by description with fallback support.
        
        Args:
            description (str): The description to search for
            fallback_address: Address to return if description not found
            
        Returns:
            int/str: The address if found, fallback_address otherwise
        """
        try:
            if self.tag_manager:
                address = self.tag_manager.get_address_by_description(description)
                if address is None:
                    print(f"Warning: Description '{description}' not found.")
                    if fallback_address is not None:
                        print(f"Using fallback address {fallback_address} for '{description}'")
                        return fallback_address
                    return None
                return address
            else:
                print(f"Warning: No tag_manager available for '{description}'")
                return fallback_address
        except Exception as e:
            print(f"Exception in get_address_by_description('{description}'): {e}")
            return fallback_address

# --- Manual Control Tab --- #
class ManualControlTabQt(QWidget):
    """Manual Control Tab for step-by-step execution of the marking process"""
    
    def __init__(self, parent, tag_manager, laser_control, servo_control, camera_control, modbus_io=None):
        super().__init__(parent)
        self.parent = parent
        self.tag_manager = tag_manager
        self.laser_control = laser_control
        self.servo_control = servo_control
        self.camera_control = camera_control
        self.modbus_io = modbus_io
        self.current_step = 1
        self.step_status = {}  # Store status of each step
        self.init_ui()
        
        
        # Timer for updating current position
        self.position_update_timer = QTimer(self)
        self.position_update_timer.timeout.connect(self.update_current_position)
        self.position_update_timer.start(200)  # Update every 200ms
        
    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)
        
        # --- Header ---
        header_label = QLabel("🎛️ Manual Control - Step-by-Step Execution")
        header_label.setStyleSheet("font-size: 18px; font-weight: bold; color: #333; padding: 10px; background: #e9ecef; border-radius: 8px;")
        main_layout.addWidget(header_label)
        
        # --- Current Step Display ---
        current_step_frame = QFrame()
        current_step_frame.setFrameStyle(QFrame.StyledPanel)
        current_step_frame.setStyleSheet("QFrame { background-color: #f8f9fa; border: 2px solid #007bff; border-radius: 8px; padding: 10px; }")
        current_step_layout = QHBoxLayout(current_step_frame)
        
        self.current_step_label = QLabel("Current Step: 1")
        self.current_step_label.setStyleSheet("font-size: 16px; font-weight: bold; color: #007bff;")
        current_step_layout.addWidget(self.current_step_label)
        
        self.step_description_label = QLabel("Auto Mode Check")
        self.step_description_label.setStyleSheet("font-size: 14px; color: #495057;")
        current_step_layout.addWidget(self.step_description_label)
        
        current_step_layout.addStretch()
        
        # Reset button
        reset_btn = QPushButton("🔄 Reset to Step 1")
        reset_btn.setStyleSheet("""
            QPushButton {
                background-color: #6c757d;
                color: white;
                font-weight: bold;
                padding: 8px 16px;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #5a6268;
            }
        """)
        reset_btn.clicked.connect(self.reset_to_step_1)
        current_step_layout.addWidget(reset_btn)
        
        main_layout.addWidget(current_step_frame)
        
        # --- VIN Input Section ---
        vin_frame = QFrame()
        vin_frame.setFrameStyle(QFrame.StyledPanel)
        vin_frame.setStyleSheet("QFrame { background-color: #fff3cd; border: 2px solid #ffc107; border-radius: 8px; padding: 10px; }")
        vin_layout = QHBoxLayout(vin_frame)
        
        vin_label = QLabel("🚗 VIN Number:")
        vin_label.setStyleSheet("font-size: 14px; font-weight: bold; color: #856404;")
        vin_layout.addWidget(vin_label)
        
        self.vin_input = QLineEdit()
        self.vin_input.setPlaceholderText("Enter VIN number here...")
        self.vin_input.setStyleSheet("""
            QLineEdit {
                font-size: 14px;
                padding: 8px;
                border: 2px solid #ced4da;
                border-radius: 6px;
                background-color: white;
            }
            QLineEdit:focus {
                border-color: #007bff;
            }
        """)
        self.vin_input.setMinimumWidth(300)
        vin_layout.addWidget(self.vin_input)
        
        # Clear VIN button
        clear_vin_btn = QPushButton("🗑️ Clear")
        clear_vin_btn.setStyleSheet("""
            QPushButton {
                background-color: #dc3545;
                color: white;
                font-weight: bold;
                padding: 8px 16px;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #c82333;
            }
        """)
        clear_vin_btn.clicked.connect(self.clear_vin)
        vin_layout.addWidget(clear_vin_btn)
        
        main_layout.addWidget(vin_frame)
        
        # --- Manual Control Buttons ---
        control_group = QGroupBox("🎮 Manual Control Operations")
        control_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                font-size: 14px;
                color: #333;
                border: 2px solid #17a2b8;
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
        
        # Create scroll area for manual control operations
        control_scroll = QScrollArea()
        control_scroll.setWidgetResizable(True)
        control_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        control_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        control_scroll.setMaximumHeight(300)  # Limit height to prevent taking too much space
        control_scroll.setStyleSheet("""
            QScrollArea {
                border: none;
                background: transparent;
            }
            QScrollBar:horizontal {
                background: #f0f0f0;
                height: 12px;
                border-radius: 6px;
            }
            QScrollBar::handle:horizontal {
                background: #c0c0c0;
                border-radius: 6px;
                min-width: 20px;
            }
            QScrollBar::handle:horizontal:hover {
                background: #a0a0a0;
            }
            QScrollBar:vertical {
                background: #f0f0f0;
                width: 12px;
                border-radius: 6px;
            }
            QScrollBar::handle:vertical {
                background: #c0c0c0;
                border-radius: 6px;
                min-height: 20px;
            }
            QScrollBar::handle:vertical:hover {
                background: #a0a0a0;
            }
        """)
        
        # Create widget to hold all control elements
        control_widget = QWidget()
        control_layout = QVBoxLayout(control_widget)
        control_layout.setSpacing(8)
        control_layout.setContentsMargins(10, 10, 10, 10)
        
        # Servo Control Section
        servo_frame = QFrame()
        servo_frame.setFrameStyle(QFrame.StyledPanel)
        servo_frame.setStyleSheet("QFrame { background-color: #e3f2fd; border: 1px solid #2196f3; border-radius: 6px; padding: 8px; }")
        servo_layout = QVBoxLayout(servo_frame)  # Changed to VBoxLayout for better organization
        
        # Servo Control Header
        servo_header = QHBoxLayout()
        servo_label = QLabel("⚙️ Servo Control:")
        servo_label.setStyleSheet("font-weight: bold; color: #1976d2; font-size: 12px;")
        servo_header.addWidget(servo_label)
        servo_header.addStretch()
        servo_layout.addLayout(servo_header)
        
        # Servo Basic Controls Row
        servo_basic_row = QHBoxLayout()
        servo_basic_row.setSpacing(4)
        
        # Servo buttons
        self.servo_on_btn = QPushButton("SERVO ON")
        self.servo_on_btn.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        self.servo_on_btn.clicked.connect(self.manual_servo_on)
        servo_basic_row.addWidget(self.servo_on_btn)
        
        self.servo_off_btn = QPushButton("SERVO OFF")
        self.servo_off_btn.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #da190b;
            }
        """)
        self.servo_off_btn.clicked.connect(self.manual_servo_off)
        servo_basic_row.addWidget(self.servo_off_btn)
        
        self.servo_home_btn = QPushButton("SERVO HOME")
        self.servo_home_btn.setStyleSheet("""
            QPushButton {
                background-color: #ff9800;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #e68900;
            }
        """)
        self.servo_home_btn.clicked.connect(self.manual_servo_home)
        servo_basic_row.addWidget(self.servo_home_btn)
        
        self.servo_reset_btn = QPushButton("SERVO RESET")
        self.servo_reset_btn.setStyleSheet("""
            QPushButton {
                background-color: #9c27b0;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #7b1fa2;
            }
        """)
        self.servo_reset_btn.clicked.connect(self.manual_servo_reset)
        servo_basic_row.addWidget(self.servo_reset_btn)
        
        servo_layout.addLayout(servo_basic_row)
        
        # Positioning Controls Row
        servo_position_row = QHBoxLayout()
        servo_position_row.setSpacing(4)
        
        # Target Position Input
        target_label = QLabel("🎯 Target:")
        target_label.setStyleSheet("font-weight: bold; color: #1976d2; font-size: 11px;")
        servo_position_row.addWidget(target_label)
        
        self.target_position_input = QDoubleSpinBox()
        self.target_position_input.setRange(-1000.0, 1000.0)
        self.target_position_input.setDecimals(2)
        self.target_position_input.setValue(0.0)
        self.target_position_input.setSuffix(" mm")
        self.target_position_input.setStyleSheet("""
            QDoubleSpinBox {
                font-size: 11px;
                padding: 4px;
                border: 1px solid #ced4da;
                border-radius: 4px;
                background-color: white;
            }
        """)
        self.target_position_input.setMinimumWidth(100)
        servo_position_row.addWidget(self.target_position_input)
        
        # Absolute Move Button
        self.move_absolute_btn = QPushButton("MOVE ABS")
        self.move_absolute_btn.setStyleSheet("""
            QPushButton {
                background-color: #2196f3;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #1976d2;
            }
        """)
        self.move_absolute_btn.clicked.connect(self.manual_move_absolute)
        servo_position_row.addWidget(self.move_absolute_btn)
        
        # Stop Motion Button
        self.stop_motion_btn = QPushButton("STOP")
        self.stop_motion_btn.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #da190b;
            }
        """)
        self.stop_motion_btn.clicked.connect(self.manual_stop_motion)
        servo_position_row.addWidget(self.stop_motion_btn)
        
        servo_layout.addLayout(servo_position_row)
        
        # Current Position and Jog Controls Row
        servo_jog_row = QHBoxLayout()
        servo_jog_row.setSpacing(4)
        
        # Current Position Display
        current_pos_label = QLabel("📍 Current:")
        current_pos_label.setStyleSheet("font-weight: bold; color: #1976d2; font-size: 11px;")
        servo_jog_row.addWidget(current_pos_label)
        
        self.current_position_label = QLabel("0.00 mm")
        self.current_position_label.setStyleSheet("""
            QLabel {
                font-size: 12px;
                font-weight: bold;
                color: #2196f3;
                background-color: #e3f2fd;
                padding: 4px 8px;
                border: 1px solid #2196f3;
                border-radius: 4px;
            }
        """)
        servo_jog_row.addWidget(self.current_position_label)
        
        # Jog Controls
        jog_label = QLabel("🔄 Jog:")
        jog_label.setStyleSheet("font-weight: bold; color: #1976d2; font-size: 11px;")
        servo_jog_row.addWidget(jog_label)
        
        self.jog_positive_btn = QPushButton("JOG +")
        self.jog_positive_btn.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        self.jog_positive_btn.setCheckable(True)
        self.jog_positive_btn.clicked.connect(self.manual_jog_positive)
        servo_jog_row.addWidget(self.jog_positive_btn)
        
        self.jog_negative_btn = QPushButton("JOG -")
        self.jog_negative_btn.setStyleSheet("""
            QPushButton {
                background-color: #ff9800;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #e68900;
            }
        """)
        self.jog_negative_btn.setCheckable(True)
        self.jog_negative_btn.clicked.connect(self.manual_jog_negative)
        servo_jog_row.addWidget(self.jog_negative_btn)
        
        self.jog_stop_btn = QPushButton("JOG STOP")
        self.jog_stop_btn.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #da190b;
            }
        """)
        self.jog_stop_btn.clicked.connect(self.manual_jog_stop)
        servo_jog_row.addWidget(self.jog_stop_btn)
        
        servo_layout.addLayout(servo_jog_row)
        
        control_layout.addWidget(servo_frame)
        
        # Cutting Control Section
        cutting_frame = QFrame()
        cutting_frame.setFrameStyle(QFrame.StyledPanel)
        cutting_frame.setStyleSheet("QFrame { background-color: #fff3e0; border: 1px solid #ff9800; border-radius: 6px; padding: 8px; }")
        cutting_layout = QHBoxLayout(cutting_frame)
        
        cutting_label = QLabel("✂️ Cutting Control:")
        cutting_label.setStyleSheet("font-weight: bold; color: #f57c00; font-size: 12px;")
        cutting_layout.addWidget(cutting_label)
        
        # Cutting buttons
        self.cutter_up_btn = QPushButton("CUTTER UP")
        self.cutter_up_btn.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        self.cutter_up_btn.clicked.connect(self.manual_cutter_up)
        cutting_layout.addWidget(self.cutter_up_btn)
        
        self.cutter_down_btn = QPushButton("CUTTER DOWN")
        self.cutter_down_btn.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #da190b;
            }
        """)
        self.cutter_down_btn.clicked.connect(self.manual_cutter_down)
        cutting_layout.addWidget(self.cutter_down_btn)
        
        self.trigger_cut_btn = QPushButton("TRIGGER CUT")
        self.trigger_cut_btn.setStyleSheet("""
            QPushButton {
                background-color: #e91e63;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #c2185b;
            }
        """)
        self.trigger_cut_btn.clicked.connect(self.manual_trigger_cut)
        cutting_layout.addWidget(self.trigger_cut_btn)
        
        control_layout.addWidget(cutting_frame)
        
        # Bin Selection Section
        bin_frame = QFrame()
        bin_frame.setFrameStyle(QFrame.StyledPanel)
        bin_frame.setStyleSheet("QFrame { background-color: #f3e5f5; border: 1px solid #9c27b0; border-radius: 6px; padding: 8px; }")
        bin_layout = QHBoxLayout(bin_frame)
        
        bin_label = QLabel("📦 Bin Selection:")
        bin_label.setStyleSheet("font-weight: bold; color: #7b1fa2; font-size: 12px;")
        bin_layout.addWidget(bin_label)
        
        # Bin selection buttons
        self.bin1_btn = QPushButton("BIN 1")
        self.bin1_btn.setStyleSheet("""
            QPushButton {
                background-color: #2196f3;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #1976d2;
            }
        """)
        self.bin1_btn.clicked.connect(self.manual_bin1_select)
        bin_layout.addWidget(self.bin1_btn)
        
        self.bin2_btn = QPushButton("BIN 2")
        self.bin2_btn.setStyleSheet("""
            QPushButton {
                background-color: #ff9800;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #e68900;
            }
        """)
        self.bin2_btn.clicked.connect(self.manual_bin2_select)
        bin_layout.addWidget(self.bin2_btn)
        
        self.center_btn = QPushButton("CENTER")
        self.center_btn.setStyleSheet("""
            QPushButton {
                background-color: #9c27b0;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #7b1fa2;
            }
        """)
        self.center_btn.clicked.connect(self.manual_center_select)
        bin_layout.addWidget(self.center_btn)
        
        self.clear_bin_btn = QPushButton("CLEAR BIN")
        self.clear_bin_btn.setStyleSheet("""
            QPushButton {
                background-color: #6c757d;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #5a6268;
            }
        """)
        self.clear_bin_btn.clicked.connect(self.manual_clear_bin)
        bin_layout.addWidget(self.clear_bin_btn)
        
        control_layout.addWidget(bin_frame)
        
        # Set the control widget as the scroll area's widget
        control_scroll.setWidget(control_widget)
        
        # Add the scroll area to the control group layout
        control_group_layout = QVBoxLayout(control_group)
        control_group_layout.addWidget(control_scroll)
        
        # Add the control group to the main layout
        main_layout.addWidget(control_group)
        
        # --- Steps Grid ---
        steps_group = QGroupBox("📋 Process Steps")
        steps_group.setStyleSheet("""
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
        steps_layout = QVBoxLayout(steps_group)
        
        # Create scrollable steps area
        steps_scroll = QScrollArea()
        steps_scroll.setWidgetResizable(True)
        steps_scroll.setMaximumHeight(400)
        steps_scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        
        steps_widget = QWidget()
        self.steps_grid = QGridLayout(steps_widget)
        self.steps_grid.setSpacing(8)
        
        # Define all steps with their descriptions
        self.steps_info = [
            (1, "Auto Mode Check", "Check if auto mode is enabled"),
            (2, "Auto Start Check", "Check if auto start is triggered"),
            (3, "Scan Trigger", "Check scanner mode"),
            (4, "VIN Present", "Check if VIN is entered"),
            (5, "All Interlocks", "Check all safety interlocks"),
            (6, "TESA Tape", "Check TESA tape detection"),
            (7, "Color Sensor", "Check color sensor status"),
            (8, "Laser Ready", "Check if laser is ready"),
            (9, "Laser Error", "Check for laser errors"),
            (10, "Servo Ready", "Check if servo is ready"),
            (11, "Servo Move & Cut", "Move servo and trigger cutting"),
            (12, "Build WX Command", "Build WX command for laser"),
            (13, "Job Change", "Change camera job"),
            (14, "Camera Program Change", "Change camera program"),
            (15, "Camera Compare", "Compare camera data"),
            (16, "Camera Trigger", "Trigger camera capture"),
            (17, "WX Sent", "Send WX command to laser"),
            (18, "WX Compare", "Compare WX command response"),
            (19, "Laser Marking", "Execute laser marking")
        ]
        
        self.step_buttons = {}
        self.step_status_labels = {}
        
        for i, (step_num, step_name, step_desc) in enumerate(self.steps_info):
            row = i // 2
            col = i % 2
            
            # Step frame
            step_frame = QFrame()
            step_frame.setFrameStyle(QFrame.StyledPanel)
            step_frame.setStyleSheet("""
                QFrame {
                    background-color: #f8f9fa;
                    border: 1px solid #dee2e6;
                    border-radius: 6px;
                    padding: 8px;
                }
                QFrame:hover {
                    border-color: #007bff;
                }
            """)
            step_layout = QVBoxLayout(step_frame)
            
            # Step header
            step_header = QHBoxLayout()
            step_num_label = QLabel(f"Step {step_num}")
            step_num_label.setStyleSheet("font-weight: bold; color: #007bff; font-size: 12px;")
            step_header.addWidget(step_num_label)
            
            # Status indicator
            status_label = QLabel("⏳ Waiting")
            status_label.setStyleSheet("font-size: 10px; color: #6c757d; font-weight: bold;")
            self.step_status_labels[step_num] = status_label
            step_header.addWidget(status_label)
            step_header.addStretch()
            
            step_layout.addLayout(step_header)
            
            # Step name
            name_label = QLabel(step_name)
            name_label.setStyleSheet("font-weight: bold; color: #495057; font-size: 11px;")
            step_layout.addWidget(name_label)
            
            # Step description
            desc_label = QLabel(step_desc)
            desc_label.setStyleSheet("color: #6c757d; font-size: 10px;")
            desc_label.setWordWrap(True)
            step_layout.addWidget(desc_label)
            
            # Execute button
            execute_btn = QPushButton(f"▶ Execute Step {step_num}")
            execute_btn.setStyleSheet("""
                QPushButton {
                    background-color: #28a745;
                    color: white;
                    font-weight: bold;
                    padding: 6px 12px;
                    border-radius: 4px;
                    border: none;
                    font-size: 10px;
                }
                QPushButton:hover {
                    background-color: #218838;
                }
                QPushButton:disabled {
                    background-color: #6c757d;
                }
            """)
            execute_btn.clicked.connect(lambda checked, step=step_num: self.execute_step(step))
            self.step_buttons[step_num] = execute_btn
            step_layout.addWidget(execute_btn)
            
            self.steps_grid.addWidget(step_frame, row, col)
        
        steps_scroll.setWidget(steps_widget)
        steps_layout.addWidget(steps_scroll)
        main_layout.addWidget(steps_group)
        
        # --- Status Log ---
        log_group = QGroupBox("📋 Execution Log")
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
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(150)
        self.log_text.setStyleSheet("""
            QTextEdit {
                background-color: #f8f9fa;
                border: 1px solid #dee2e6;
                border-radius: 4px;
                padding: 8px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 11px;
            }
        """)
        log_layout.addWidget(self.log_text)
        
        # Clear log button
        clear_log_btn = QPushButton("🗑️ Clear Log")
        clear_log_btn.setStyleSheet("""
            QPushButton {
                background-color: #dc3545;
                color: white;
                font-weight: bold;
                padding: 6px 12px;
                border-radius: 4px;
                border: none;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #c82333;
            }
        """)
        clear_log_btn.clicked.connect(self.clear_log)
        log_layout.addWidget(clear_log_btn)
        
        main_layout.addWidget(log_group)
        
        # Initialize step status
        self.update_step_display()
        
    def log_message(self, message):
        """Add message to log with timestamp"""
        from datetime import datetime
        timestamp = datetime.now().strftime('%H:%M:%S')
        self.log_text.append(f"[{timestamp}] {message}")
        
    def clear_log(self):
        """Clear the execution log"""
        self.log_text.clear()
        self.log_message("Log cleared")
        
    def reset_to_step_1(self):
        """Reset to step 1 and clear all status"""
        self.current_step = 1
        self.step_status = {}
        self.vin_input.clear()  # Clear VIN input
        self.update_step_display()
        self.log_message("Reset to Step 1 - VIN cleared")
        
    def clear_vin(self):
        """Clear the VIN input field and reset marking completion flag"""
        self.vin_input.clear()
        # Reset marking completion flag to allow new marking cycle
        if hasattr(self.parent, '_marking_completed'):
            self.parent._marking_completed = False
        if hasattr(self.parent, '_last_marked_vin'):
            self.parent._last_marked_vin = None
        self.log_message("VIN cleared - ready for new marking cycle")
        
    # --- Manual Control Button Methods ---
    
    def manual_servo_on(self):
        """Manual servo ON operation"""
        try:
            if self.servo_control:
                self.servo_control.servo_on()
                self.log_message("Manual: SERVO ON executed")
            else:
                self.log_message("Manual: SERVO ON failed - no servo control")
        except Exception as e:
            self.log_message(f"Manual: SERVO ON error - {str(e)}")
            
    def manual_servo_off(self):
        """Manual servo OFF operation"""
        try:
            if self.servo_control:
                self.servo_control.servo_off()
                self.log_message("Manual: SERVO OFF executed")
            else:
                self.log_message("Manual: SERVO OFF failed - no servo control")
        except Exception as e:
            self.log_message(f"Manual: SERVO OFF error - {str(e)}")
            
    def manual_servo_home(self):
        """Manual servo HOME operation"""
        try:
            if self.servo_control:
                self.servo_control.home()
                self.log_message("Manual: SERVO HOME executed")
            else:
                self.log_message("Manual: SERVO HOME failed - no servo control")
        except Exception as e:
            self.log_message(f"Manual: SERVO HOME error - {str(e)}")
            
    def manual_servo_reset(self):
        """Manual servo RESET operation"""
        try:
            if self.servo_control:
                self.servo_control.reset()
                self.log_message("Manual: SERVO RESET executed")
            else:
                self.log_message("Manual: SERVO RESET failed - no servo control")
        except Exception as e:
            self.log_message(f"Manual: SERVO RESET error - {str(e)}")
            
    def manual_cutter_up(self):
        """Manual cutter UP operation"""
        try:
            if hasattr(self.parent, 'handle_cutter_up'):
                self.parent.handle_cutter_up()
                self.log_message("Manual: CUTTER UP executed")
            else:
                self.log_message("Manual: CUTTER UP failed - no cutter control")
        except Exception as e:
            self.log_message(f"Manual: CUTTER UP error - {str(e)}")
            
    def manual_cutter_down(self):
        """Manual cutter DOWN operation"""
        try:
            if hasattr(self.parent, 'handle_cutter_down'):
                self.parent.handle_cutter_down()
                self.log_message("Manual: CUTTER DOWN executed")
            else:
                self.log_message("Manual: CUTTER DOWN failed - no cutter control")
        except Exception as e:
            self.log_message(f"Manual: CUTTER DOWN error - {str(e)}")
            
    def manual_trigger_cut(self):
        """Manual trigger cut operation"""
        try:
            if hasattr(self.parent, '_trigger_cut'):
                self.parent._trigger_cut()
                self.log_message("Manual: TRIGGER CUT executed")
            else:
                self.log_message("Manual: TRIGGER CUT failed - no cut trigger control")
        except Exception as e:
            self.log_message(f"Manual: TRIGGER CUT error - {str(e)}")
            
    def manual_bin1_select(self):
        """Manual BIN 1 selection - Move to LEFT position"""
        try:
            # Use the new position control system
            left_pos_addr = self.tag_manager.get_address_by_description('LEFT POSITION', 58)
            if left_pos_addr is not None:
                # Method 1: Direct hardware write
                if self.modbus_io:
                    result = self.modbus_io.write_output(left_pos_addr, True)
                    print(f"[DEBUG] Manual Write: LEFT POSITION -> address {left_pos_addr}, value True, result: {result}")
                
                # Method 2: Update tag manager
                self.tag_manager.set_value(left_pos_addr, True)
                
                # Auto-clear after 500ms
                from PyQt5.QtCore import QTimer
                QTimer.singleShot(500, lambda: self._clear_left_position(left_pos_addr))
                
                # Trigger position control system
                if hasattr(self, '_handle_advance_pulse_trigger'):
                    self._handle_advance_pulse_trigger()
                
                self.log_message("Manual: BIN 1 selected - Moving to LEFT position")
                # ✅ CLEAR VIN NUMBER AFTER MANUAL BIN1 SELECTION
                if hasattr(self, 'vin_input') and self.vin_input:
                    self.vin_input.clear()
                    self.log_message("VIN number cleared after manual Bin1 selection")
            else:
                self.log_message("Manual: BIN 1 selection failed - LEFT POSITION address not found")
        except Exception as e:
            self.log_message(f"Manual: BIN 1 selection error - {str(e)}")
    
    def _clear_left_position(self, left_pos_addr):
        """Clear LEFT position tag"""
        if self.modbus_io:
            self.modbus_io.write_output(left_pos_addr, False)
        self.tag_manager.set_value(left_pos_addr, False)
            
    def manual_bin2_select(self):
        """Manual BIN 2 selection - Move to RIGHT position"""
        try:
            # Use the new position control system
            right_pos_addr = self.tag_manager.get_address_by_description('RIGHT POSITION', 59)
            if right_pos_addr is not None:
                # Method 1: Direct hardware write
                if self.modbus_io:
                    result = self.modbus_io.write_output(right_pos_addr, True)
                    print(f"[DEBUG] Manual Write: RIGHT POSITION -> address {right_pos_addr}, value True, result: {result}")
                
                # Method 2: Update tag manager
                self.tag_manager.set_value(right_pos_addr, True)
                
                # Auto-clear after 500ms
                from PyQt5.QtCore import QTimer
                QTimer.singleShot(500, lambda: self._clear_right_position(right_pos_addr))
                
                # Trigger position control system
                if hasattr(self, '_handle_advance_pulse_trigger'):
                    self._handle_advance_pulse_trigger()
                
                self.log_message("Manual: BIN 2 selected - Moving to RIGHT position")
                # ✅ CLEAR VIN NUMBER AFTER MANUAL BIN2 SELECTION
                if hasattr(self, 'vin_input') and self.vin_input:
                    self.vin_input.clear()
                    self.log_message("VIN number cleared after manual Bin2 selection")
            else:
                self.log_message("Manual: BIN 2 selection failed - RIGHT POSITION address not found")
        except Exception as e:
            self.log_message(f"Manual: BIN 2 selection error - {str(e)}")
    
    def _clear_right_position(self, right_pos_addr):
        """Clear RIGHT position tag"""
        if self.modbus_io:
            self.modbus_io.write_output(right_pos_addr, False)
        self.tag_manager.set_value(right_pos_addr, False)
            
    def manual_center_select(self):
        """Manual CENTER position selection - Move to CENTER position"""
        try:
            # Use the new position control system
            center_pos_addr = self.tag_manager.get_address_by_description('CENTER POSITION', 60)
            if center_pos_addr is not None:
                # Method 1: Direct hardware write
                if self.modbus_io:
                    result = self.modbus_io.write_output(center_pos_addr, True)
                    print(f"[DEBUG] Manual Write: CENTER POSITION -> address {center_pos_addr}, value True, result: {result}")
                
                # Method 2: Update tag manager
                self.tag_manager.set_value(center_pos_addr, True)
                
                # Auto-clear after 500ms
                from PyQt5.QtCore import QTimer
                QTimer.singleShot(500, lambda: self._clear_center_position(center_pos_addr))
                
                # Trigger position control system
                if hasattr(self, '_handle_advance_pulse_trigger'):
                    self._handle_advance_pulse_trigger()
                
                self.log_message("Manual: CENTER position selected - Moving to CENTER position")
                # ✅ CLEAR VIN NUMBER AFTER MANUAL CENTER SELECTION
                if hasattr(self, 'vin_input') and self.vin_input:
                    self.vin_input.clear()
                    self.log_message("VIN number cleared after manual Center selection")
            else:
                self.log_message("Manual: CENTER selection failed - CENTER POSITION address not found")
        except Exception as e:
            self.log_message(f"Manual: CENTER selection error - {str(e)}")
    
    def _clear_center_position(self, center_pos_addr):
        """Clear CENTER position tag"""
        if self.modbus_io:
            self.modbus_io.write_output(center_pos_addr, False)
        self.tag_manager.set_value(center_pos_addr, False)
    
    def _clear_bin1_selection(self, bin1_addr):
        """Clear BIN1 SELECT tag"""
        if self.modbus_io:
            self.modbus_io.write_output(bin1_addr, False)
        self.tag_manager.set_value(bin1_addr, False)
    
    def _clear_bin2_selection(self, bin2_addr):
        """Clear BIN2 SELECT tag"""
        if self.modbus_io:
            self.modbus_io.write_output(bin2_addr, False)
        self.tag_manager.set_value(bin2_addr, False)
    
    def _verify_servo_position(self, target_position, tolerance=0.1):
        """Verify if servo has reached the target position"""
        try:
            if not self.servo_control:
                return False
            
            current_position = self.servo_control.get_position()
            if current_position is None:
                return False
            
            # Check if position is within tolerance
            position_diff = abs(float(current_position) - float(target_position))
            return position_diff <= tolerance
            
        except Exception as e:
            self.append_status_log(f"Position verification error: {str(e)}")
            return False
    
    def _start_position_verification(self, target_position, on_position_reached):
        """Start monitoring servo position until target is reached"""
        self._target_cutting_position = target_position
        self._cutting_sequence_active = True
        
        # Create timer for position verification
        if self._cutting_position_verification_timer:
            self._cutting_position_verification_timer.stop()
        
        self._cutting_position_verification_timer = QTimer(self)
        self._cutting_position_verification_timer.timeout.connect(
            lambda: self._check_position_and_trigger_cutting(on_position_reached)
        )
        self._cutting_position_verification_timer.start(100)  # Check every 100ms
    
    def _check_position_and_trigger_cutting(self, on_position_reached):
        """Check if servo position is reached and trigger cutting"""
        if not self._cutting_sequence_active:
            return
        
        if self._verify_servo_position(self._target_cutting_position):
            # Position reached, stop verification timer
            if self._cutting_position_verification_timer:
                self._cutting_position_verification_timer.stop()
            
            self.append_status_log(f"Servo position verified at {self._target_cutting_position}")
            self._cutting_sequence_active = False
            
            # Trigger cutting sequence
            self._execute_cutting_sequence(on_position_reached)
        else:
            # Position not reached yet, continue monitoring
            pass
    
    def _execute_cutting_sequence(self, on_cut_complete):
        """Execute the cutting sequence with cutter coils"""
        try:
            # Step 1: Set cutter down coil to True
            cutter_down_addr = self.get_address_by_description('CUTTER REV OUT', 129)
            if cutter_down_addr is not None:
                if self.modbus_io:
                    result = self.modbus_io.write_output(cutter_down_addr, True)
                    print(f"[DEBUG] Cutting: CUTTER DOWN -> address {cutter_down_addr}, value True, result: {result}")
                self.tag_manager.set_value(cutter_down_addr, True)
                self.append_status_log("Cutting: Cutter down coil activated")
            
            # Step 2: Wait 500ms then set cutter up coil to True
            QTimer.singleShot(500, lambda: self._complete_cutting_sequence(cutter_down_addr, on_cut_complete))
            
        except Exception as e:
            error_msg = f"Cutting sequence error: {str(e)}"
            self.append_status_log(error_msg)
            self._show_servo_popup("Cutting Error", error_msg, "error")
            if on_cut_complete:
                on_cut_complete()
    
    def _complete_cutting_sequence(self, cutter_down_addr, on_cut_complete):
        """Complete the cutting sequence and monitor collection tray"""
        try:
            # Set cutter up coil to True
            cutter_up_addr = self.get_address_by_description('CUTTER FWD OUT', 128)
            if cutter_up_addr is not None:
                if self.modbus_io:
                    result = self.modbus_io.write_output(cutter_up_addr, True)
                    print(f"[DEBUG] Cutting: CUTTER UP -> address {cutter_up_addr}, value True, result: {result}")
                self.tag_manager.set_value(cutter_up_addr, True)
                self.append_status_log("Cutting: Cutter up coil activated")
            
            # Reset cutter down coil
            if cutter_down_addr is not None:
                if self.modbus_io:
                    self.modbus_io.write_output(cutter_down_addr, False)
                self.tag_manager.set_value(cutter_down_addr, False)
            
            # Start monitoring collection tray for cutting completion
            self._start_cutting_completion_monitoring(on_cut_complete)
            
        except Exception as e:
            error_msg = f"Cutting completion error: {str(e)}"
            self.append_status_log(error_msg)
            self._show_servo_popup("Cutting Error", error_msg, "error")
            if on_cut_complete:
                on_cut_complete()
    
    def _start_cutting_completion_monitoring(self, on_cut_complete):
        """Monitor collection tray input to confirm cutting completion"""
        # Create timer for cutting completion monitoring
        if self._cutting_completion_timer:
            self._cutting_completion_timer.stop()
        
        self._cutting_completion_timer = QTimer(self)
        self._cutting_completion_timer.timeout.connect(
            lambda: self._check_cutting_completion(on_cut_complete)
        )
        self._cutting_completion_timer.start(100)  # Check every 100ms
    
    def _check_cutting_completion(self, on_cut_complete):
        """Check if collection tray input confirms cutting completion"""
        try:
            # Get collection tray input tag
            collection_tray_addr = self.get_address_by_description('COLLECTION TRAY', 40)
            if collection_tray_addr is not None:
                collection_tray_active = bool(self.tag_manager.get_value(collection_tray_addr))
                
                if collection_tray_active:
                    # Cutting completed, stop monitoring
                    if self._cutting_completion_timer:
                        self._cutting_completion_timer.stop()
                    
                    self.append_status_log("Cutting completed - Collection tray activated")
                    
                    # Reset cutter up coil
                    cutter_up_addr = self.get_address_by_description('CUTTER FWD OUT', 128)
                    if cutter_up_addr is not None:
                        if self.modbus_io:
                            self.modbus_io.write_output(cutter_up_addr, False)
                        self.tag_manager.set_value(cutter_up_addr, False)
                    
                    # Call completion callback
                    if on_cut_complete:
                        on_cut_complete()
                else:
                    # Collection tray not active yet, continue monitoring
                    pass
            else:
                # Collection tray tag not found, assume completion after timeout
                self.append_status_log("Warning: Collection tray tag not found, assuming cutting completion")
                if self._cutting_completion_timer:
                    self._cutting_completion_timer.stop()
                if on_cut_complete:
                    on_cut_complete()
                    
        except Exception as e:
            error_msg = f"Cutting completion monitoring error: {str(e)}"
            self.append_status_log(error_msg)
            if self._cutting_completion_timer:
                self._cutting_completion_timer.stop()
            if on_cut_complete:
                on_cut_complete()
    
    def manual_clear_bin(self):
        """Manual clear bin selection"""
        try:
            # Clear all position tags
            left_pos_addr = self.tag_manager.get_address_by_description('LEFT POSITION', 58)
            right_pos_addr = self.tag_manager.get_address_by_description('RIGHT POSITION', 59)
            center_pos_addr = self.tag_manager.get_address_by_description('CENTER POSITION', 60)
            
            # Method 1: Direct hardware write
            if self.modbus_io:
                if left_pos_addr is not None:
                    self.modbus_io.write_output(left_pos_addr, False)
                if right_pos_addr is not None:
                    self.modbus_io.write_output(right_pos_addr, False)
                if center_pos_addr is not None:
                    self.modbus_io.write_output(center_pos_addr, False)
            
            # Method 2: Update tag manager
            if left_pos_addr is not None:
                self.tag_manager.set_value(left_pos_addr, False)
            if right_pos_addr is not None:
                self.tag_manager.set_value(right_pos_addr, False)
            if center_pos_addr is not None:
                self.tag_manager.set_value(center_pos_addr, False)
                
            self.log_message("Manual: All position selections cleared")
        except Exception as e:
            self.log_message(f"Manual: BIN clear error - {str(e)}")
            
    # --- Advanced Servo Control Methods ---
    
    def manual_move_absolute(self):
        """Manual absolute move to target position"""
        try:
            if self.servo_control:
                position = self.target_position_input.value()
                self.servo_control.move_absolute(position)
                self.log_message(f"Manual: Moving to absolute position {position} mm")
            else:
                self.log_message("Manual: MOVE ABS failed - no servo control")
        except Exception as e:
            self.log_message(f"Manual: MOVE ABS error - {str(e)}")
            
    def manual_stop_motion(self):
        """Manual stop motion"""
        try:
            if self.servo_control:
                self.servo_control.stop()
                self.log_message("Manual: Motion stopped")
            else:
                self.log_message("Manual: STOP failed - no servo control")
        except Exception as e:
            self.log_message(f"Manual: STOP error - {str(e)}")
            
    def manual_jog_positive(self):
        """Manual jog positive direction"""
        try:
            if self.servo_control:
                # Stop any existing jog
                self.servo_control.stop_jog()
                try:
                      # cutting_addr_fwd = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 86)
                      # cutting_addr_fwd_val= bool(self.tag_manager.get_value(cutting_addr_fwd))
                      # cutting_addr_rev = self.tag_manager.get_address_by_description('CUTTER REV OUT', 87)
                      # cutting_addr_rev_val = bool(self.tag_manager.get_value(cutting_addr_rev))
                      # cutting_REED_DN = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 54)
                      # cutting_REED_DN_val= bool(self.tag_manager.get_value(cutting_REED_DN))
                      # if cutting_REED_DN_val:
                      #     self.modbus_io.write_output(cutting_addr_fwd, False)
                      #     self.tag_manager.set_value(cutting_addr_fwd, False)
                      #     self.modbus_io.write_output(cutting_addr_rev, True)
                      #     self.tag_manager.set_value(cutting_addr_rev, True)
                      #     # QMessageBox.warning(self, "else if condition error ",f"values={cutting_addr_fwd,cutting_addr_fwd_val,cutting_addr_rev,cutting_addr_rev_val}")
                      #     QMessageBox.warning(self, f"cutter is down from front{cutting_addr_fwd,cutting_addr_fwd_val,cutting_addr_rev_val,cutting_REED_DN_val}")
                      # # if cutting_REED_DN_val   : 
                      pass     
                    #   self.cutting_addr_fwd2 = self.tag_manager.get_address_by_description('CUTTER FWD OUT', 86)
                    #   self.cutting_addr_fwd_val2= bool(self.tag_manager.get_value(self.cutting_addr_fwd2))
                    #   self.cutting_addr_rev2 = self.tag_manager.get_address_by_description('CUTTER REV OUT', 87)
                    #   self.cutting_addr_rev_val2 = bool(self.tag_manager.get_value(self.cutting_addr_rev2))
                    #   self.cutting_REED_DN2 = self.tag_manager.get_address_by_description('CUTTER DN REED SW', 54)
                    #   self.cutting_REED_DN_val2= bool(self.tag_manager.get_value(self.cutting_REED_DN2))
                    #   print(f"jogging forward error in manual mode cutter read val  ={self.cutting_REED_DN_val2} and addr={self.cutting_addr_fwd2} cut fw val ={self.cutting_addr_fwd_val2}") 
                    #   if self.cutting_REED_DN_val or self.cutting_addr_fwd_val:
                    #           self.modbus_io.write_output(self.cutting_addr_fwd, False)
                    #           self.tag_manager.set_value(self.cutting_addr_fwd, False)
                    #           self.modbus_io.write_output(self.cutting_addr_rev, True)
                    #           self.tag_manager.set_value(self.cutting_addr_rev, True)
                    #   if  not self.cutting_REED_DN_val:
                    #       return                                   
                    #   self.servo_control.jog(1)  # 1 for positive direction
                except Exception as e:
                     print(f"jogging forward error in manual mode ={e}") 
                # Start positive jog
                # self.servo_control.jog(1)  # 1 for positive direction
                self.jog_negative_btn.setChecked(False)  # Uncheck negative
                self.log_message("Manual: Jog positive started")
            else:
                self.jog_positive_btn.setChecked(False)
                self.log_message("Manual: JOG + failed - no servo control")
        except Exception as e:
            self.jog_positive_btn.setChecked(False)
            self.log_message(f"Manual: JOG + error - {str(e)}")
            
    def manual_jog_negative(self):
        """Manual jog negative direction"""
        try:
            if self.servo_control:
                # Stop any existing jog
                self.servo_control.stop_jog()
                
                # Start negative jog
                self.servo_control.jog(0)  # 0 for negative direction
                self.jog_positive_btn.setChecked(False)  # Uncheck positive
                self.log_message("Manual: Jog negative started")
            else:
                self.jog_negative_btn.setChecked(False)
                self.log_message("Manual: JOG - failed - no servo control")
        except Exception as e:
            self.jog_negative_btn.setChecked(False)
            self.log_message(f"Manual: JOG - error - {str(e)}")
            
    def manual_jog_stop(self):
        """Manual stop jogging"""
        try:
            if self.servo_control:
                self.servo_control.stop_jog()
                self.jog_positive_btn.setChecked(False)
                self.jog_negative_btn.setChecked(False)
                self.log_message("Manual: Jog stopped")
            else:
                self.log_message("Manual: JOG STOP failed - no servo control")
        except Exception as e:
            self.log_message(f"Manual: JOG STOP error - {str(e)}")
            
    def update_current_position(self):
        """Update current position display using cached value"""
        try:
            if self.servo_control and hasattr(self.servo_control, 'current_position'):
                position = self.servo_control.current_position
                self.current_position_label.setText(f"{position:.2f} mm")
            else:
                self.current_position_label.setText("N/A")
        except Exception as e:
            self.current_position_label.setText("Error")
        
    def update_step_display(self):
        """Update the current step display and button states"""
        self.current_step_label.setText(f"Current Step: {self.current_step}")
        
        # Update step description
        for step_num, step_name, step_desc in self.steps_info:
            if step_num == self.current_step:
                self.step_description_label.setText(step_name)
                break
        
        # Update button states and status
        for step_num in self.step_buttons:
            button = self.step_buttons[step_num]
            status_label = self.step_status_labels[step_num]
            
            if step_num < self.current_step:
                # Completed steps
                button.setEnabled(False)
                button.setText(f"✅ Completed")
                button.setStyleSheet("""
                    QPushButton {
                        background-color: #28a745;
                        color: white;
                        font-weight: bold;
                        padding: 6px 12px;
                        border-radius: 4px;
                        border: none;
                        font-size: 10px;
                    }
                """)
                status_label.setText("✅ Completed")
                status_label.setStyleSheet("font-size: 10px; color: #28a745; font-weight: bold;")
                
            elif step_num == self.current_step:
                # Current step
                button.setEnabled(True)
                button.setText(f"▶ Execute Step {step_num}")
                button.setStyleSheet("""
                    QPushButton {
                        background-color: #007bff;
                        color: white;
                        font-weight: bold;
                        padding: 6px 12px;
                        border-radius: 4px;
                        border: none;
                        font-size: 10px;
                    }
                    QPushButton:hover {
                        background-color: #0056b3;
                    }
                """)
                status_label.setText("🎯 Current")
                status_label.setStyleSheet("font-size: 10px; color: #007bff; font-weight: bold;")
                
            else:
                # Future steps
                button.setEnabled(False)
                button.setText(f"⏳ Step {step_num}")
                button.setStyleSheet("""
                    QPushButton {
                        background-color: #6c757d;
                        color: white;
                        font-weight: bold;
                        padding: 6px 12px;
                        border-radius: 4px;
                        border: none;
                        font-size: 10px;
                    }
                """)
                status_label.setText("⏳ Waiting")
                status_label.setStyleSheet("font-size: 10px; color: #6c757d; font-weight: bold;")
                
    def execute_step(self, step_num):
        """Execute a specific step manually"""
        self.log_message(f"Executing Step {step_num}: {self.steps_info[step_num-1][1]}")
        
        try:
            success = False
            message = ""
            
            if step_num == 1:
                # Auto Mode Check
                auto_mode_tag = self.tag_manager.get_address_by_description('AUTO')
                auto_mode = bool(self.tag_manager.get_value(auto_mode_tag))
                success = auto_mode
                message = f"Step1 Auto mode: {'ON' if auto_mode else 'OFF'}"
                
            elif step_num == 2:
                # Auto Start Check
                auto_start_tag = self.tag_manager.get_address_by_description('AUTO START')
                auto_start = bool(self.tag_manager.get_value(auto_start_tag))
                success = auto_start
                message = f"Step2 Auto start: {'ON' if auto_start else 'OFF'}"
                
            elif step_num == 3:
                # Scan Trigger
                scan_tag = self.tag_manager.get_address_by_description('SCANNER MODE')
                scan_trigger = bool(self.tag_manager.get_value(scan_tag))
                success = scan_trigger
                message = f"Step3 Scan trigger: {'ON' if scan_trigger else 'OFF'}"
                
            elif step_num == 4:
                # VIN Present - Check VIN input field
                vin = self.vin_input.text().strip()
                success = bool(vin)
                if success:
                    message = f"Step4 VIN present: {vin}"
                else:
                    message = "Step4 VIN present: VIN not entered - please enter VIN number"
                
            elif step_num == 5:
                # All Interlocks - Use actual interlock addresses from parent
                if hasattr(self.parent, 'interlock_mappings'):
                    # Use the same interlock mappings as the parent class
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
                                'TESA TAPE DETECTION SENSOR': 36,
                                'CUTTER COVER SENSOR': 38,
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
                                'SMOKE DETECTOR ALARM': 33
                            }
                            interlock_addrs.append(fallback_map.get(desc, 0))
                
                # Check each interlock individually and collect failures
                failed_interlocks = []
                for i, (name, addr) in enumerate(zip(interlock_names, interlock_addrs)):
                    value = self.tag_manager.get_value(addr)
                    if not value:
                        failed_interlocks.append(f"{name} (Addr {addr})")
                
                interlocks_ok = len(failed_interlocks) == 0
                success = interlocks_ok
                
                if interlocks_ok:
                    message = f"Interlocks: OK (All {len(interlock_addrs)} interlocks passed)"
                else:
                    # Show detailed failure information in UI message
                    failed_list = ', '.join(failed_interlocks)
                    message = f"Interlocks: FAIL - Failed: {failed_list}"
                
            elif step_num == 6:
                # TESA Tape
                tesa_addr = self.tag_manager.get_address_by_description('TESA TAPE DETECTION SENSOR')
                if tesa_addr is None:
                    tesa_addr = 36  # Fallback address
                tesa_ok = bool(self.tag_manager.get_value(tesa_addr))
                success = tesa_ok
                if tesa_ok:
                    message = f"TESA tape: OK (Address {tesa_addr})"
                else:
                    message = f"TESA tape: FAIL (Address {tesa_addr} - No tape detected)"
                
            elif step_num == 7:
                # Color Sensor
                color_addr = self.tag_manager.get_address_by_description('COLOR SENSOR')
                if color_addr is None:
                    color_addr = 101  # Fallback address
                color_ok = bool(self.tag_manager.get_value(color_addr))
                success = color_ok
                if color_ok:
                    message = f"Color sensor: OK (Address {color_addr})"
                else:
                    message = f"Color sensor: FAIL (Address {color_addr} - No color detected)"
                
            elif step_num == 8:
                # Laser Ready
                if hasattr(self.parent, '_check_laser_ready'):
                    success = self.parent._check_laser_ready()
                else:
                    success = True  # Assume ready for manual mode
                message = f"Laser ready: {'OK' if success else 'FAIL'}"
                
            elif step_num == 9:
                # Laser Error
                if hasattr(self.parent, '_check_laser_error'):
                    laser_error = not self.parent._check_laser_error()
                else:
                    laser_error = True  # Assume no error for manual mode
                success = laser_error
                message = f"Laser error: {'None' if laser_error else 'Present'}"
                
            elif step_num == 10:
                # Servo Ready
                if hasattr(self.parent, '_check_servo_ready'):
                    success = self.parent._check_servo_ready()
                    
                else:
                    success = True  # Assume ready for manual mode
                message = f"Servo ready: {'OK' if success else 'FAIL'}"
                
            elif step_num == 11:
                # Servo Move & Cut
                success = True  # Manual execution
                message = "Servo move and cut executed manually"
                
            elif step_num == 12:
                # Build WX Command
                success = True  # Manual execution
                message = "WX command built manually"
                
            elif step_num == 13:
                # Job Change
                success = True  # Manual execution
                message = "Job change executed manually"
                
            elif step_num == 14:
                # Camera Program Change
                success = True  # Manual execution
                message = "Camera program change executed manually"
                
            elif step_num == 15:
                # Camera Compare
                success = True  # Manual execution
                message = "Camera compare executed manually"
                
            elif step_num == 16:
                # Camera Trigger
                success = True  # Manual execution
                message = "Camera trigger executed manually"
                
            elif step_num == 17:
                # WX Sent
                success = True  # Manual execution
                message = "WX command sent manually"
                
            elif step_num == 18:
                # WX Compare
                success = True  # Manual execution
                message = "WX compare executed manually"
                
            elif step_num == 19:
                # Laser Marking
                success = True  # Manual execution
                message = "Laser marking executed manually"
                
            elif step_num == 20:
                # Marking Done Check
                success = True  # Manual execution
                message = "Marking done check executed manually"
                
            elif step_num == 21:
                # Camera Post-Mark
                success = True  # Manual execution
                message = "Camera post-mark executed manually"
                
            elif step_num == 22:
                # Bin Selection
                success = True  # Manual execution
                message = "Bin selection executed manually"
                
            elif step_num == 23:
                # Process Complete
                success = True  # Manual execution
                message = "Process complete - all steps finished"
            
            # Update step status
            self.step_status[step_num] = success
            self.log_message(f"Step {step_num} result: {message}")
            
            if success:
                # Move to next step
                self.current_step = step_num + 1
                if self.current_step > 19:
                    self.log_message("🎉 All steps completed!")
                    self.current_step = 19  # Stay at last step
                self.update_step_display()
            else:
                self.log_message(f"❌ Step {step_num} failed - retry required")
                
        except Exception as e:
            self.log_message(f"❌ Error executing step {step_num}: {str(e)}")
            self.step_status[step_num] = False


# --- Example Usage --- #
if __name__ == '__main__':
    import os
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

