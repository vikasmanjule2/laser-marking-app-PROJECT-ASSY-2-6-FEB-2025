import json
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit, QGroupBox, QFormLayout, QMessageBox
from PyQt5.QtCore import Qt, pyqtSignal, QTimer

LVDT_CONFIG_FILE = 'lvdt_config.json'

class LvdtSettingsTabQt(QWidget):
    lvdt_ok_signal = pyqtSignal(bool)

    def __init__(self, tag_manager, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.lvdt_tag = self._find_lvdt_tag()
        self.min_value = 0
        self.max_value = 1000
        self.init_ui()
        self.load_config()
        self.update_lvdt_value()
        # Add timer for live updates
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update_lvdt_value)
        self._timer.start(500)

    def _find_lvdt_tag(self):
        # 1) Prefer device-labelled LVDT holding register
        for tag in self.tag_manager.tags:
            if tag.get('type') == 'holding_register' and (tag.get('device') or '').upper() == 'LVDT':
                return tag
        # 2) Fallback: name/description contains 'LVDT'
        for tag in self.tag_manager.tags:
            if tag.get('type') == 'holding_register':
                name = (tag.get('name') or '').upper()
                desc = (tag.get('description') or '').upper()
                if 'LVDT' in name or 'LVDT' in desc:
                    return tag
        # 3) Last resort: first holding register
        for tag in self.tag_manager.tags:
            if tag.get('type') == 'holding_register':
                return tag
        print('[LVDT] No holding_register tag found. Please create a holding_register tag for LVDT in tags.json')
        return None

    def init_ui(self):
        layout = QVBoxLayout(self)
        form_group = QGroupBox('LVDT Settings')
        form_layout = QFormLayout(form_group)
        self.min_edit = QLineEdit()
        self.max_edit = QLineEdit()
        form_layout.addRow('Minimum Value:', self.min_edit)
        form_layout.addRow('Maximum Value:', self.max_edit)
        layout.addWidget(form_group)

        self.value_label = QLabel('Current LVDT Value: ---')
        self.value_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.value_label)

        self.status_label = QLabel('Status: Unknown')
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet('font-weight: bold; color: gray;')
        layout.addWidget(self.status_label)

        btn_row = QHBoxLayout()
        save_btn = QPushButton('Save')
        save_btn.clicked.connect(self.save_config)
        load_btn = QPushButton('Load')
        load_btn.clicked.connect(self.load_config)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(load_btn)
        layout.addLayout(btn_row)

    def update_lvdt_value(self):
        value = self.get_lvdt_value()
        if value is None:
            self.value_label.setText('Current LVDT Value: ---')
            self.status_label.setText('Status: Unknown')
            self.status_label.setStyleSheet('font-weight: bold; color: gray;')
            self.lvdt_ok_signal.emit(False)
            return
        self.value_label.setText(f'Current LVDT Value: {value}')
        try:
            min_v = float(self.min_edit.text())
            max_v = float(self.max_edit.text())
        except ValueError:
            self.status_label.setText('Status: Invalid min/max')
            self.status_label.setStyleSheet('font-weight: bold; color: orange;')
            self.lvdt_ok_signal.emit(False)
            return
        if min_v <= value <= max_v:
            self.status_label.setText('Status: OK')
            self.status_label.setStyleSheet('font-weight: bold; color: green;')
            self.lvdt_ok_signal.emit(True)
        else:
            self.status_label.setText('Status: Out of Range')
            self.status_label.setStyleSheet('font-weight: bold; color: red;')
            self.lvdt_ok_signal.emit(False)

    def get_lvdt_value(self):
        if not self.lvdt_tag:
            return None
        # Use type-aware lookup so values at the same numeric address but different types don't collide
        return self.tag_manager.get_value(
            self.lvdt_tag['address'],
            self.lvdt_tag.get('type', 'holding_register'),
            self.lvdt_tag.get('device')
        )

    def save_config(self):
        try:
            min_v = float(self.min_edit.text())
            max_v = float(self.max_edit.text())
            with open(LVDT_CONFIG_FILE, 'w') as f:
                json.dump({'min': min_v, 'max': max_v}, f)
            QMessageBox.information(self, 'Saved', 'LVDT min/max values saved.')
        except Exception as e:
            QMessageBox.critical(self, 'Error', f'Failed to save config: {e}')

    def load_config(self):
        try:
            with open(LVDT_CONFIG_FILE, 'r') as f:
                data = json.load(f)
            self.min_edit.setText(str(data.get('min', 0)))
            self.max_edit.setText(str(data.get('max', 1000)))
        except Exception:
            self.min_edit.setText('0')
            self.max_edit.setText('1000') 