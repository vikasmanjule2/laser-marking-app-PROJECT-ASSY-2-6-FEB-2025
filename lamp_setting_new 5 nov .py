from PyQt5.QtWidgets import QWidget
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
        # Include common operations; JSON may contain additional keys like "FILM LACK"
        self.operations = ["AUTO RUN", "STOP", "ERROR", "INITIALIZING", "FILM LACK"]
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

    def update_lamps(self):
        # Stop all blink timers
        for timer in self.blink_timers.values():
            timer.stop()
        self.blink_timers.clear()

        # Turn all lamps off initially
        for lamp_num in range(1, self.lamp_count + 1):
            address = self.get_lamp_address(lamp_num)
            if self.modbus_io and self.allow_writes:
                self.modbus_io.write_output(address, 0)
            self.lamp_states[lamp_num] = "OFF"

        # Use current_operation directly - it should be set by the calling code
        # The auto_run_cb checkbox is only for UI mode, not for headless operation
        current_op = getattr(self, 'current_operation', None)
        
        # Fallback: check auto_run_cb only if it exists and is checked
        if current_op is None and hasattr(self, 'auto_run_cb') and self.auto_run_cb.isChecked():
            current_op = "AUTO RUN"

        # Apply the settings for the current operation
        if current_op is not None:
            settings = self.config.get(current_op, {})
            print(f"[TowerLampControl] Applying lamp settings for operation: {current_op}")
            for lamp_num_str, behavior in settings.items():
                try:
                    lamp_num = int(lamp_num_str)
                    # Only process valid lamp numbers
                    if 1 <= lamp_num <= self.lamp_count:
                        address = self.get_lamp_address(lamp_num)

                        if behavior == "ON":
                            if self.modbus_io and self.allow_writes:
                                self.modbus_io.write_output(address, 1)
                            self.lamp_states[lamp_num] = "ON"
                            print(f"[TowerLampControl] Lamp {lamp_num} (addr {address}) set to ON")
                        elif behavior == "BLINK":
                            self.start_blinking(lamp_num, address)
                            print(f"[TowerLampControl] Lamp {lamp_num} (addr {address}) set to BLINK")
                except (ValueError, KeyError):
                    continue
        else:
            print(f"[TowerLampControl] No operation set, all lamps OFF")

        self.update_lamp_displays()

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
        return {
            "STOP": {"1": "OFF", "2": "ON", "3": "OFF", "4": "OFF", "5": "OFF"},
            "AUTO RUN": {"1": "OFF", "2": "OFF", "3": "ON", "4": "OFF", "5": "OFF"},
            "ERROR": {"1": "BLINK", "2": "ON", "3": "OFF", "4": "OFF", "5": "OFF"},
            "INITIALIZING": {"1": "OFF", "2": "OFF", "3": "BLINK", "4": "OFF", "5": "OFF"},
            "FILM LACK": {"1": "OFF", "2": "OFF", "3": "ON", "4": "BLINK", "5": "OFF"},
            "addresses": {"1": "93", "2": "94", "3": "95", "4": "96", "5": "97"}
        }

    def start_blinking(self, lamp_num, address):
        # Only start blinking for valid lamp numbers
        if 1 <= lamp_num <= self.lamp_count:
            self.lamp_states[lamp_num] = "BLINK"
            self.blink_state = True
            
            if self.modbus_io and self.allow_writes:
                self.modbus_io.write_output(address, 1)
            
            timer = QTimer(self)
            timer.setInterval(10000)  # 500ms blink interval
            timer.timeout.connect(lambda: self.toggle_blink(lamp_num, address))
            timer.start()
            self.blink_timers[lamp_num] = timer

    def toggle_blink(self, lamp_num, address):
        # Only toggle blinking for valid lamp numbers
        if 1 <= lamp_num <= self.lamp_count:
            self.blink_state = not self.blink_state
            if self.modbus_io and self.allow_writes:
                self.modbus_io.write_output(address, 1 if self.blink_state else 0)
            self.update_lamp_displays()

    def save_config(self):
        # Save lamp addresses
        # Prefer tags.json fixed addresses when available
        addresses = {}
        for ln in range(1, self.lamp_count + 1):
            if ln in self.tags_addresses:
                addresses[str(ln)] = str(self.tags_addresses[ln])
            else:
                addresses[str(ln)] = self.addr_inputs[ln].currentText()
        self.config["addresses"] = addresses
        
        # Save behaviors from inline radio buttons
        for op in self.operations:
            op_map = {}
            lamp_map = self.behavior_btns.get(op, {})
            for ln in range(1, self.lamp_count + 1):
                btns = lamp_map.get(ln, {}).get('buttons', {})
                val = 'OFF'
                if btns.get('ON') and btns['ON'].isChecked():
                    val = 'ON'
                elif btns.get('BLINK') and btns['BLINK'].isChecked():
                    val = 'BLINK'
                op_map[str(ln)] = val
            self.config[op] = op_map
        
        with open(CONFIG_FILE, 'w') as f:
            json.dump(self.config, f, indent=4)
        # Notify listeners (e.g., live headless controller) with the new config
        try:
            self.config_saved.emit(self.config)
        except Exception:
            pass

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f)
        return {}

    def closeEvent(self, event):
        for timer in self.blink_timers.values():
            timer.stop()
        self.save_config()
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