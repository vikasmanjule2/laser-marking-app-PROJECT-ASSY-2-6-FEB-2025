from PyQt5.QtWidgets import QWidget
import globals
class LampSegment(QWidget):
    """Lightweight widget that draws a single lamp rectangle with gradient.
    It reads color/state from the parent controller to avoid duplicating logic.
    """
    def __init__(self, controller, lamp_num, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.lamp_num = lamp_num
        self.setFixedSize(60, 60)
        # Subtle shadow for modern feel
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(6)
        shadow.setOffset(0, 1)
        shadow.setColor(QColor(0, 0, 0, 120))
        self.setGraphicsEffect(shadow)
        # self.tag_manager = globals.tag_manager

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()
        color = QColor(self.controller.lamp_colors[self.lamp_num])
        # Determine effective ON based on state and blink
        state = self.controller.lamp_states.get(self.lamp_num)
        is_on = state == "ON" or (state == "BLINK" and getattr(self.controller, 'blink_state', False))
        grad = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
        if is_on:
            grad.setColorAt(0.0, color.lighter(135))
            grad.setColorAt(0.6, color)
            grad.setColorAt(1.0, color.darker(120))
        else:
            dim = color.darker(300)
            grad.setColorAt(0.0, dim.lighter(110))
            grad.setColorAt(0.6, dim)
            grad.setColorAt(1.0, dim.darker(110))
        painter.setBrush(QBrush(grad))
        painter.setPen(Qt.NoPen)
        r = rect.adjusted(0, 0, -1, -1)
        painter.drawRoundedRect(r, 8, 8)

import json
import os
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QLabel, QPushButton,
    QApplication, QRadioButton, QSizePolicy, QCheckBox, QComboBox, QButtonGroup,
    QGraphicsDropShadowEffect
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QPixmap, QColor, QPalette, QPainter, QBrush, QLinearGradient


CONFIG_FILE = "lamp_config.json"


class TowerLampControl(QWidget):
    # Emitted when configuration is saved; carries the full in-memory config
    config_saved = pyqtSignal(dict)
    def __init__(self, modbus_io=None, parent=None, allow_writes=False):
        super().__init__(parent)
        self.modbus_io = modbus_io
        # When False, suppress all Modbus writes (safe for UI testing)
        self.allow_writes = allow_writes
        self.lamp_states = {}
        self.blink_timers = {}
        self.last_operation = None
        # Add debounce control and state tracking
        self.last_lamp_states = {i: None for i in range(1, 6)}  # Initialize for lamps 1-5
        self.last_output_states = {i: None for i in range(1, 6)}  # Track actual output states
        self.blink_enabled = False  # Disable blinking by default
        self.blink_state = False  # Global blink state for all lamps
        # Include common operations; JSON may contain additional keys like "FILM LACK"
        self.operations = ["AUTO RUN", "STOP", "ERROR", "INITIALIZING", "FILM LACK","LAMP TEST"]
        self.lamp_count = 5  # We have exactly 5 lamps
        self.lamp_colors = {
            1: QColor(255, 0, 0),    # Red
            2: QColor(255, 165, 0),  # Amber
            3: QColor(0, 255, 0),    # Green
            4: QColor(0, 0, 255),    # Blue
            5: QColor(255, 255, 255)   # White
        }
        self.lamp_names = {
            1: "RED",
            2: "AMBER",
            3: "GREEN",
            4: "BLUE",
            5: "WHITE"
        }
        # Load config and tag-based addresses
        self.config = self.load_config()
        self.tags_addresses = self._load_tower_lamp_addresses_from_tags()
        # Storage for inline behavior radio controls
        self.behavior_btns = {}
        self.behavior_containers = {}
        self.setup_ui()

    def _load_tower_lamp_addresses_from_tags(self):
        """Read tags.json and return a mapping {lamp_num:int -> address:int} for Tower Lamp 1.
        Expected descriptions:
          - TOWER LAMP 1 RED -> lamp 1
          - TOWER LAMP 1 AMBER -> lamp 2
          - TOWER LAMP 1 GREEN -> lamp 3
          - TOWER LAMP 1 BLUE -> lamp 4
          - TOWER LAMP 1 WHITE -> lamp 5
        """
        try:
            tags_path = os.path.join(os.path.dirname(__file__), 'tags.json')
            if not os.path.exists(tags_path):
                return {}
            with open(tags_path, 'r') as f:
                tags = json.load(f)
            desc_to_lamp = {
                'TOWER LAMP 1 RED': 1,
                'TOWER LAMP 1 AMBER': 2,
                'TOWER LAMP 1 GREEN': 3,
                'TOWER LAMP 1 BLUE': 4,
                'TOWER LAMP 1 WHITE': 5,
            }
            result = {}
            for t in tags:
                try:
                    if t.get('type') == 'coil':
                        desc = str(t.get('description', '')).strip().upper()
                        if desc in desc_to_lamp:
                            lamp_num = desc_to_lamp[desc]
                            result[lamp_num] = int(t.get('address'))
                except Exception:
                    continue
            return result
        except Exception:
            return {}

    def setup_ui(self):
        self.setWindowTitle("Tower Lamp Control")
        self.setMinimumWidth(800)

        main_layout = QHBoxLayout()
        main_layout.setSpacing(20)

        # Left side: Operation selection
        ops_group = QGroupBox("Operation Mode")
        ops_layout = QVBoxLayout()
        
        # Add operation radio buttons
        self.operation_btns = {}
        for op in self.operations:
            rb = QRadioButton(op)
            rb.toggled.connect(lambda checked, o=op: self.on_operation_selected(o, checked))
            ops_layout.addWidget(rb)
            self.operation_btns[op] = rb
        
        # Add auto-run checkbox
        self.auto_run_cb = QCheckBox("Auto Run Active")
        self.auto_run_cb.stateChanged.connect(self.on_auto_run_changed)
        ops_layout.addWidget(self.auto_run_cb)

        # Test Mode: gate Modbus writes from this UI
        self.test_mode_cb = QCheckBox("Test Mode (Write to Modbus)")
        self.test_mode_cb.setChecked(self.allow_writes)
        self.test_mode_cb.stateChanged.connect(self.on_test_mode_changed)
        ops_layout.addWidget(self.test_mode_cb)
        
        ops_group.setLayout(ops_layout)
        main_layout.addWidget(ops_group, 1)

        # Center: Tower lamp visualization
        lamp_viz_group = QGroupBox("Tower Lamp Visualization")
        lamp_viz_group.setStyleSheet("QGroupBox{margin:0px; padding:0px;}")
        lamp_viz_layout = QVBoxLayout()
        # Remove vertical gaps between rows
        lamp_viz_layout.setSpacing(0)
        lamp_viz_layout.setContentsMargins(0, 0, 0, 0)
        
        self.lamp_displays = {}
        for lamp_num in range(1, self.lamp_count + 1):
            lamp_widget = LampSegment(self, lamp_num, self)
            lamp_widget.setObjectName(f"lamp_{lamp_num}")
            lamp_widget.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            self.lamp_displays[lamp_num] = lamp_widget
            
            lamp_row = QHBoxLayout()
            lamp_row.setContentsMargins(0, 0, 0, 0)
            lamp_row.setSpacing(0)
            name_label = QLabel(self.lamp_names[lamp_num])
            name_label.setMargin(5)
            name_label.setFixedHeight(60)
            name_label.setFixedWidth(50)
            name_label.setMinimumHeight(60)
            name_label.setMaximumHeight(60)
            name_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            name_label.setAlignment(Qt.AlignVCenter | Qt.AlignVCenter)
            name_label.setStyleSheet("margin:0px; padding:0px;")
            lamp_row.addWidget(name_label)
            # Provide longer horizontal gap between name and rectangle
            lamp_row.addSpacing(1)
            lamp_row.addWidget(lamp_widget)
            # Small gap between rectangle and behavior toggles
            lamp_row.addSpacing(1)

            # Inline behavior controls (rounded toggle buttons): one set per operation, per lamp
            for op in self.operations:
                container = QWidget()
                ch = QHBoxLayout(container)
                ch.setContentsMargins(0, 0, 0, 0)
                ch.setSpacing(4)
                group = QButtonGroup(self)
                group.setExclusive(True)
                # Create rounded-toggle QPushButtons
                def make_btn(text):
                    b = QPushButton(text)
                    b.setCheckable(True)
                    b.setCursor(Qt.PointingHandCursor)
                    key = text.lower()
                    b.setObjectName(f"btn_{key}")
                    b.setToolTip(f"Set {self.lamp_names[lamp_num]} to {text} in {op}")
                    # Modern pill-style outlined/filled look per state
                    colors = {
                        'off': {'border': '#6b7280', 'fill': '#4b5563', 'text_on': '#f8fafc', 'text_off': 'black'},
                        'on': {'border': '#16a34a', 'fill': '#16a34a', 'text_on': '#f8fafc', 'text_off': 'black'},
                        'blink': {'border': '#f59e0b', 'fill': '#f59e0b', 'text_on': '#0f172a', 'text_off': 'black'},
                    }
                    c = colors.get(key, colors['off'])
                    b.setStyleSheet(
                        f"QPushButton{{background: transparent; border:1px solid {c['border']}; border-radius:14px; padding:4px 12px; color:{c['text_off']};}}"
                        f"QPushButton:hover{{background: rgba(255,255,255,0.05);}}"
                        f"QPushButton:pressed{{background: rgba(255,255,255,0.08);}}"
                        f"QPushButton:checked{{background:{c['fill']}; color:{c['text_on']}; border-color:{c['border']};}}"
                    )
                    b.setMinimumHeight(50)
                    b.setMinimumWidth(64)
                    b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
                    return b
                btn_off = make_btn("OFF")
                btn_on = make_btn("ON")
                btn_blink = make_btn("BLINK")
                group.addButton(btn_off)
                group.addButton(btn_on)
                group.addButton(btn_blink)
                ch.addWidget(btn_off)
                ch.addWidget(btn_on)
                ch.addWidget(btn_blink)
                # Set initial based on config
                curr = str(self.config.get(op, {}).get(str(lamp_num), "OFF")).upper()
                if curr == "ON":
                    btn_on.setChecked(True)
                elif curr == "BLINK":
                    btn_blink.setChecked(True)
                else:
                    btn_off.setChecked(True)
                # Connect change -> update config on True state
                btn_off.toggled.connect(lambda checked, o=op, ln=lamp_num: checked and self._set_behavior(o, ln, "OFF"))
                btn_on.toggled.connect(lambda checked, o=op, ln=lamp_num: checked and self._set_behavior(o, ln, "ON"))
                btn_blink.toggled.connect(lambda checked, o=op, ln=lamp_num: checked and self._set_behavior(o, ln, "BLINK"))

                lamp_row.addWidget(container)
                container.setVisible(False)
                self.behavior_btns.setdefault(op, {})[lamp_num] = {
                    'group': group,
                    'buttons': {'OFF': btn_off, 'ON': btn_on, 'BLINK': btn_blink}
                }
                self.behavior_containers.setdefault(op, {})[lamp_num] = container

            lamp_viz_layout.addLayout(lamp_row)
        
        lamp_viz_group.setLayout(lamp_viz_layout)
        main_layout.addWidget(lamp_viz_group, 1)

        # Right side: Lamp controls
        control_group = QGroupBox("Lamp Configuration")
        control_layout = QVBoxLayout()
        
        # Add lamp address configuration
        addr_group = QGroupBox("Modbus Addresses")
        addr_layout = QVBoxLayout()
        self.addr_inputs = {}
        for lamp_num in range(1, self.lamp_count + 1):
            row = QHBoxLayout()
            row.addWidget(QLabel(f"{self.lamp_names[lamp_num]} Address:"))
            addr_input = QComboBox()
            # Populate a reasonable range to cover our coil addresses
            addr_input.addItems([str(i) for i in range(0, 151)])
            # Prefer addresses from tags.json, else config, else 0
            if lamp_num in self.tags_addresses:
                tag_addr_str = str(self.tags_addresses[lamp_num])
                # Ensure the tag address exists in the list for proper selection
                if addr_input.findText(tag_addr_str) == -1:
                    addr_input.insertItem(0, tag_addr_str)
                addr_input.setCurrentText(tag_addr_str)
                # Lock editing if pulled from tags.json to avoid mismatch
                addr_input.setEnabled(False)
            else:
                addr_input.setCurrentText(str(self.config.get("addresses", {}).get(str(lamp_num), "0")))
            self.addr_inputs[lamp_num] = addr_input
            row.addWidget(addr_input)
            addr_layout.addLayout(row)
        addr_group.setLayout(addr_layout)
        control_layout.addWidget(addr_group)
        
        # Legacy behavior configuration (dropdowns) is removed in favor of inline toggles near rectangles
        self.behavior_controls = {}
        
        # Add save button (modern primary pill style)
        save_btn = QPushButton("Save Configuration")
        save_btn.setObjectName("btn_save_config")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setMinimumHeight(44)
        save_btn.setMinimumWidth(200)
        save_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        save_btn.setStyleSheet(
            "QPushButton#btn_save_config{"
            "  background:#2563EB; color:#FFFFFF; border: none;"
            "  border-radius:22px; padding:8px 16px; font-weight:600;"
            "}"
            "QPushButton#btn_save_config:hover{background:#1D4ED8;}"
            "QPushButton#btn_save_config:pressed{background:#1E40AF;}"
            "QPushButton#btn_save_config:disabled{background:#3B82F6; color:#E5E7EB;}"
        )
        save_btn.clicked.connect(self.save_config)
        control_layout.addWidget(save_btn)
        
        control_group.setLayout(control_layout)
        main_layout.addWidget(control_group, 2)

        self.setLayout(main_layout)
        self.update_lamp_displays()
        # Ensure only the selected operation's toggles are visible
        # Default to first operation if none selected
        current = getattr(self, 'current_operation', None) or (self.operations[0] if self.operations else None)
        if current:
            self._update_behavior_visibility(current)

    def paintEvent(self, event):
        # No custom painting needed at controller level; children paint themselves
        super().paintEvent(event)

    def update_lamp_displays(self):
        # Trigger each segment to repaint
        for w in self.lamp_displays.values():
            w.update()

    def reload_and_apply_config(self):
        """Force reload configuration from file and apply current operation settings"""
        self.config = self.load_config()
        self.update_lamps()

    def on_operation_selected(self, operation, checked):
        if checked:
            self.current_operation = operation
            self._update_behavior_visibility(operation)
            self.update_lamps()

    def on_auto_run_changed(self, state):
        self.update_lamps()

    def on_test_mode_changed(self, state):
        self.allow_writes = state == Qt.Checked
        # Optionally re-apply current state; writes will be gated if off
        self.update_lamps()

    def on_behavior_changed(self, operation, lamp_num, behavior):
        # Only allow lamp numbers 1-5
        if 1 <= lamp_num <= self.lamp_count:
            self.config.setdefault(operation, {})[str(lamp_num)] = behavior
            if operation == self.current_operation:
                self.update_lamps()

    def _set_behavior(self, operation, lamp_num, behavior):
        # Update config from inline radio buttons and apply if current op
        self.config.setdefault(operation, {})[str(lamp_num)] = behavior
        if operation == getattr(self, 'current_operation', None):
            self.update_lamps()

    def _update_behavior_visibility(self, active_operation):
        # Show only the active operation's toggle groups near rectangles
        for op, lamp_map in self.behavior_containers.items():
            for ln, container in lamp_map.items():
                container.setVisible(op == active_operation)

    def get_lamp_address(self, lamp_num):
        try:
            # Only return address for valid lamp numbers
            if 1 <= lamp_num <= self.lamp_count:
                # If tags.json provided addresses, use them directly
                if lamp_num in self.tags_addresses:
                    return int(self.tags_addresses[lamp_num])
                return int(self.addr_inputs[lamp_num].currentText())
            return 0
        except (ValueError, KeyError):
            return 0

    # def update_lamps(self):
    #     """Update all lamps based on current operation and configuration."""
    #     if not hasattr(self, 'current_operation'):
    #         return

    #     operation_config = self.config.get(self.current_operation, {})
    #     if self.current_operation != self.last_operation:
    #         self.last_operation  = self.current_operation
    #     # Update all lamps in a single pass
    #     for lamp_num in range(1, self.lamp_count + 1):
    #         state = operation_config.get(str(lamp_num), "OFF")
    #         address = self.tags_addresses.get(lamp_num)
    #         # last_lamp_addr2 = self.tag_manager.get_address_by_description('Ready ON', 30)
            
    #         # last_lamp_addr2_value = self.tag_manager.get_value(address)
    #         # self.last_lamp_states[lamp_num] = "ON" if last_lamp_addr2_value else "OFF"

    #         # if self.current_operation != self.last_operation:
    #         # Only update if state has changed
    #         if self.last_lamp_states.get(lamp_num) != state:
    #             self.set_lamp_state(lamp_num, state,address)
    #             self.last_lamp_states[lamp_num] = state

    #     # Update the UI
    #     self.update()

    def update_lamps(self):
        """Update all lamps based on current operation and configuration."""
        if not hasattr(self, 'current_operation'):
            return    

        operation_config = self.config.get(self.current_operation, {})
        if self.current_operation != self.last_operation:
            self.last_operation = self.current_operation
        
        # Update all lamps in a single pass
        for lamp_num in range(1, self.lamp_count + 1):
            state = operation_config.get(str(lamp_num), "OFF")
            address = self.tags_addresses.get(lamp_num)
            
            # Get the current state from tag_manager if available
            if address is not None and hasattr(globals, 'tag_manager'):
                try:
                    # Get the current value using the tag manager
                    current_value = globals.tag_manager.get_value(address)
                    # Update last_lamp_states with actual hardware state
                    self.last_lamp_states[lamp_num] = "ON" if current_value else "OFF"
                    self.last_output_states[lamp_num]  = "ON" if current_value else "OFF"
                    print(f"llllllllllllllllllllllllllllllllllllllllllamp last last status ==================={self.last_lamp_states}""""""""""""""""""""""""""")
                except Exception as e:
                    print(f"Error reading tag value for lamp {lamp_num} at address {address}: {e}")
                    self.last_lamp_states[lamp_num] = state
                    self.last_output_states[lamp_num]  = state
            else:
                # If no tag manager or address, just use the configured state
                self.last_lamp_states[lamp_num] = state
                self.last_output_states[lamp_num]  = state
            
            # Only update if the state has changed from the last known state
            if self.last_lamp_states.get(lamp_num) != state:
               self.set_lamp_state(lamp_num, state, address)        

        # Update the UI
        self.update()

    def set_lamp_state(self, lamp_num, state,address):
        """Set the state of a lamp (ON, OFF, or BLINK)."""
        # Stop any existing blink timer for this lamp
        if lamp_num in self.blink_timers:
            try:
                self.blink_timers[lamp_num].stop()
                self.blink_timers[lamp_num].deleteLater()
            except:
                pass
            del self.blink_timers[lamp_num]

        # Store the new state
        old_state = self.lamp_states.get(lamp_num)
        self.lamp_states[lamp_num] = state

        # Handle the new state
        if state == "OFF":
            self._set_lamp_output(lamp_num, False)
        elif state == "ON":
            self._set_lamp_output(lamp_num, True)
        elif state == "BLINK" and self.blink_enabled:
            # Only start blinking if blinking is enabled
            self._start_blinking(lamp_num,address)
        elif state == "BLINK":
            # If blinking is disabled, treat as ON
            self._set_lamp_output(lamp_num, True)

    def _start_blinking(self, lamp_num,address):
        """Start blinking a lamp."""
        if lamp_num in self.blink_timers:
            return
            
        # Create a new timer for this lamp
        timer = QTimer(self)
        timer.timeout.connect(lambda: self._toggle_blink(lamp_num,address))
        timer.start(1000)  # 1 second interval
        self.blink_timers[lamp_num] = timer
        
        # Start with lamp ON
        self._set_lamp_output(lamp_num, True)

    def _toggle_blink(self, lamp_num, address):
        # Only toggle blinking for valid lamp numbers
        if 1 <= lamp_num <= self.lamp_count:
            self.blink_state = not self.blink_state
            if self.modbus_io and self.allow_writes:
                self.modbus_io.write_output(address, 1 if self.blink_state else 0)
            self.update_lamp_displays()
    #  def toggle_blink(self, lamp_num, address):
    #     # Only toggle blinking for valid lamp numbers
    #     if 1 <= lamp_num <= self.lamp_count:
    #         self.blink_state = not self.blink_state
    #         if self.modbus_io and self.allow_writes:
    #             self.modbus_io.write_output(address, 1 if self.blink_state else 0)
    #         self.update_lamp_displays()

    def _set_lamp_output(self, lamp_num, is_on):
        """Helper method to set the physical lamp output."""
        # Only update if state has changed
        if self.last_output_states.get(lamp_num) == is_on:
            return
            
        self.last_output_states[lamp_num] = is_on
        
        if self.modbus_io and self.allow_writes:
            address = self.tags_addresses.get(lamp_num)
            if address is not None:
                try:
                    # Add a small delay to prevent rapid toggling
                    QTimer.singleShot(50, lambda: self._write_modbus(address, is_on))
                except Exception as e:
                    print(f"Error scheduling Modbus write for lamp {lamp_num}: {e}")
    
    def _write_modbus(self, address, value):
        """Thread-safe Modbus write with error handling."""
        try:
            if self.modbus_io and self.allow_writes:
                # current_value = globals.tag_manager.get_value(address)
                # if current_value != value:
                self.modbus_io.write_output(address, 1 if value else 0)
        except Exception as e:
            print(f"Error writing to Modbus address {address}: {e}")

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r') as f:
                    config = json.load(f)
                    # Ensure all operations have complete lamp configurations
                    for op in self.operations:
                        if op not in config:
                            config[op] = {}
                            for lamp_num in range(1, self.lamp_count + 1):
                                config[op][str(lamp_num)] = "OFF"
                    return config
            except Exception as e:
                print(f"[WARNING] Failed to load lamp config: {e}")
        # Return default configuration if file doesn't exist or is invalid
        return {}
            
    def save_config(self):
        """Save the current configuration to a JSON file."""
        try:
            with open("lamp_config.json", 'w') as f:
                json.dump(self.config, f, indent=4)
            print("Configuration saved successfully")
            # Emit the saved configuration
            self.config_saved.emit(self.config)
        except Exception as e:
            
            print(f"[ERROR] Failed to save lamp config: {e}")

    # def save_config(self):
    #     """Save the current configuration to a JSON file."""
    #     try:
    #         # Get the current configuration from the UI
    #         config = {
    #             'red_blink_on_time': self.red_on_time_spin.value(),
    #             'red_blink_off_time': self.red_off_time_spin.value(),
    #             'yellow_blink_on_time': self.yellow_on_time_spin.value(),
    #             'yellow_blink_off_time': self.yellow_off_time_spin.value(),
    #             'green_blink_on_time': self.green_on_time_spin.value(),
    #             'green_blink_off_time': self.green_off_time_spin.value(),
    #             'buzzer_on_time': self.buzzer_on_time_spin.value(),
    #             'buzzer_off_time': self.buzzer_off_time_spin.value(),
    #             'buzzer_frequency': self.buzzer_freq_spin.value()
    #         }
            
    #         # Save to file
    #         with open("lamp_config.json", 'w') as f:
    #             json.dump(config, f, indent=4)
                
    #         print("Configuration saved successfully")
    #         # Optionally, you can show a message to the user
    #         # QMessageBox.information(self, "Success", "Configuration saved successfully")
            
    #     except Exception as e:
    #         print(f"Error saving configuration: {e}")
    #         # Optionally, show an error message
    #         # QMessageBox.critical(self, "Error", f"Failed to save configuration: {e}")
            


    def closeEvent(self, event):
        # Clear the timers dictionary
        for timer in self.blink_timers.values():
            if timer is not None:
                timer.stop()
        self.blink_timers.clear()
        
        if hasattr(super(), 'closeEvent'):
            super().closeEvent(event)
        event.accept()

# Example usage
if __name__ == "__main__":
    import sys

    class MockModbusIO:
        def write_output(self, address, value):
            print(f"Modbus write - Address: {address}, Value: {value}")

    app = QApplication(sys.argv)
    window = TowerLampControl(modbus_io=MockModbusIO())
    
    # Select first operation by default
    if window.operations:
        window.operation_btns[window.operations[0]].setChecked(True)
        window.current_operation = window.operations[0]
    
    window.show()
    sys.exit(app.exec_())