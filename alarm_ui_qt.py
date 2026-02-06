from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QTreeWidget, QTreeWidgetItem, 
                             QHeaderView, QPushButton, QHBoxLayout, QSplitter,
                             QFrame, QLabel, QDialog, QTableWidget, QTableWidgetItem, QMessageBox, QGroupBox,
                             QListWidget, QListWidgetItem)
from PyQt5.QtCore import QTimer, Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QInputDialog
from tag_selector_dialog_qt import TagSelectorDialogQt
from PyQt5.QtWidgets import QLineEdit, QComboBox, QCheckBox
import pyodbc
import random

class AlarmUIQt(QWidget):
    def __init__(self, alarm_manager, db_settings=None, parent=None):
        super().__init__(parent)
        self.alarm_manager = alarm_manager
        self.db_settings = db_settings

        self.setWindowTitle("Alarms")
        main_layout = QVBoxLayout(self)
        
        # Splitter to allow resizing of active and history views
        splitter = QSplitter(Qt.Vertical)
        main_layout.addWidget(splitter)

        # Active Alarms Frame
        active_alarms_frame = QFrame()
        active_alarms_layout = QVBoxLayout(active_alarms_frame)
        active_alarms_label = QLabel("<b>Active Alarms</b>")
        active_alarms_layout.addWidget(active_alarms_label)
        
        self.active_alarms_tree = QTreeWidget()
        self.active_alarms_tree.setColumnCount(4)
        self.active_alarms_tree.setHeaderLabels(["Time", "Message", "Status", "Severity"])
        self.active_alarms_tree.header().setSectionResizeMode(QHeaderView.Stretch)
        active_alarms_layout.addWidget(self.active_alarms_tree)
        
        splitter.addWidget(active_alarms_frame)

        # --- All Alarms Frame (NEW) ---
        all_alarms_frame = QFrame()
        all_alarms_layout = QVBoxLayout(all_alarms_frame)
        all_alarms_label = QLabel("<b>All Configured Alarms</b>")
        all_alarms_layout.addWidget(all_alarms_label)
        self.all_alarms_tree = QTreeWidget()
        self.all_alarms_tree.setColumnCount(4)
        self.all_alarms_tree.setHeaderLabels(["Name", "Description", "Status", "Severity"])
        self.all_alarms_tree.header().setSectionResizeMode(QHeaderView.Stretch)
        all_alarms_layout.addWidget(self.all_alarms_tree)
        splitter.addWidget(all_alarms_frame)

        # Alarm History Frame
        history_frame = QFrame()
        history_layout = QVBoxLayout(history_frame)
        history_label = QLabel("<b>Alarm History</b>")
        history_layout.addWidget(history_label)

        self.history_tree = QTreeWidget()
        self.history_tree.setColumnCount(5)
        self.history_tree.setHeaderLabels(["Time", "Message", "Status", "Severity", "Cleared Time"])
        self.history_tree.header().setSectionResizeMode(QHeaderView.Stretch)
        history_layout.addWidget(self.history_tree)
        
        splitter.addWidget(history_frame)

        # Button layout
        button_layout = QHBoxLayout()
        self.ack_button = QPushButton("Acknowledge Selected")
        self.ack_button.clicked.connect(self.acknowledge_selected_alarm)
        button_layout.addWidget(self.ack_button)
        self.reset_btn = QPushButton("Reset")
        self.reset_btn.clicked.connect(self.reset_selected)
        button_layout.addWidget(self.reset_btn)
        button_layout.addStretch()
        main_layout.addLayout(button_layout)

        # Set initial sizes for splitter
        splitter.setSizes([self.height() // 3, self.height() // 3, self.height() // 3])

        # Timer to update the view
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_ui)
        self.timer.start(1000)

        self.update_ui()

    def update_ui(self):
        self.update_active_alarms()
        self.update_all_alarms()  # NEW
        self.update_alarm_history()

    def update_active_alarms(self):
        # Save current selection (use a unique key, e.g., time + message)
        selected_items = self.active_alarms_tree.selectedItems()
        selected_key = None
        if selected_items:
            selected_item = selected_items[0]
            selected_key = (
                selected_item.text(0),  # Time
                selected_item.text(1),  # Message
            )

        self.active_alarms_tree.clear()
        for alarm in self.alarm_manager.active_alarms:
            item = QTreeWidgetItem([
                alarm.get('time', ''),
                alarm.get('message', ''),
                alarm.get('status', ''),
                alarm.get('severity', '')
            ])
            # Color based on severity
            severity = alarm.get('severity', '').lower()
            if severity == 'critical':
                for i in range(item.columnCount()):
                    item.setBackground(i, QColor('red'))
                    item.setForeground(i, QColor('white'))
            elif severity == 'warning':
                for i in range(item.columnCount()):
                    item.setBackground(i, QColor('orange'))
            self.active_alarms_tree.addTopLevelItem(item)
            # Restore selection if this is the previously selected alarm
            if selected_key and (item.text(0), item.text(1)) == selected_key:
                item.setSelected(True)

    def update_all_alarms(self):
        self.all_alarms_tree.clear()
        # Build a status map for quick lookup
        status_map = {}
        for alarm in self.alarm_manager.active_alarms:
            status_map[alarm['name']] = alarm['status']
        for config in self.alarm_manager.alarm_configs:
            name = config.get('name', '')
            desc = config.get('description', config.get('message', ''))
            severity = config.get('severity', 'Info')
            status = status_map.get(name, 'Inactive')
            item = QTreeWidgetItem([name, desc, status, severity])
            # Color based on status/severity
            if status == 'Active':
                for i in range(item.columnCount()):
                    item.setBackground(i, QColor('red'))
                    item.setForeground(i, QColor('white'))
            elif status == 'Acknowledged':
                for i in range(item.columnCount()):
                    item.setBackground(i, QColor('yellow'))
            elif status == 'Cleared':
                for i in range(item.columnCount()):
                    item.setBackground(i, QColor('lightgray'))
            self.all_alarms_tree.addTopLevelItem(item)

    def update_alarm_history(self):
        self.history_tree.clear()
        # Limit history display to last 100 alarms for performance
        for alarm in self.alarm_manager.alarm_history[:100]:
            item = QTreeWidgetItem([
                alarm.get('time', ''),
                alarm.get('message', ''),
                alarm.get('status', ''),
                alarm.get('severity', ''),
                alarm.get('cleared_time', '')
            ])
            self.history_tree.addTopLevelItem(item)

    def acknowledge_selected_alarm(self):
        selected_items = self.active_alarms_tree.selectedItems()
        if not selected_items:
            return
        
        selected_alarm_name = selected_items[0].text(1) # Using message to identify, needs improvement
        
        # Find the alarm in the manager's active list
        for alarm in self.alarm_manager.active_alarms:
            if alarm['message'] == selected_alarm_name:
                self.alarm_manager.acknowledge_alarm(alarm['name'])
                break
        
        self.update_ui() # Refresh immediately

    def reset_selected(self):
        selected = self.active_alarms_tree.selectedItems()
        if not selected:
            QMessageBox.warning(self, "No Selection", "Select an alarm to reset.")
            return
        idx = self.active_alarms_tree.indexOfTopLevelItem(selected[0])
        # Require fingerprint/admin authentication before reset
        from alarm_ui_qt import FingerprintAuthDialog
        if not self.db_settings:
            QMessageBox.critical(self, "Error", "Database settings not found.")
            return
        def on_auth(success):
            if success:
                self.alarm_manager.clear_alarm_by_index(idx)
                QMessageBox.information(self, "Alarm Reset", "Alarm reset successful.")
            else:
                QMessageBox.warning(self, "Reset Failed", "Authentication failed. Alarm not reset.")
        dlg = FingerprintAuthDialog(self.db_settings, on_auth, parent=self)
        dlg.exec_()

    def stop_updates(self):
        self.timer.stop()

class AlarmConfigDialog(QDialog):
    def __init__(self, alarm=None, tag_manager=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Alarm Configuration")
        self.resize(700, 500)
        self.alarm = alarm or {}
        self.tag_manager = tag_manager
        self.conditions = self.alarm.get('conditions', []) if self.alarm else []
        self.init_ui()
        if alarm:
            self.load_alarm(alarm)

    def init_ui(self):
        layout = QVBoxLayout(self)
        # Name and description
        form_layout = QHBoxLayout()
        self.name_entry = QLineEdit(self.alarm.get('name', ''))
        self.desc_entry = QLineEdit(self.alarm.get('description', ''))
        form_layout.addWidget(QLabel("Name:"))
        form_layout.addWidget(self.name_entry)
        form_layout.addWidget(QLabel("Description:"))
        form_layout.addWidget(self.desc_entry)
        layout.addLayout(form_layout)
        # Severity, equipment, critical
        meta_layout = QHBoxLayout()
        self.severity_combo = QComboBox()
        self.severity_combo.addItems(["Info", "Warning", "Critical"])
        self.severity_combo.setCurrentText(self.alarm.get('severity', 'Info'))
        self.equipment_entry = QLineEdit(self.alarm.get('equipment', ''))
        self.critical_checkbox = QCheckBox("Critical")
        self.critical_checkbox.setChecked(self.alarm.get('critical', False))
        meta_layout.addWidget(QLabel("Severity:"))
        meta_layout.addWidget(self.severity_combo)
        meta_layout.addWidget(QLabel("Equipment:"))
        meta_layout.addWidget(self.equipment_entry)
        meta_layout.addWidget(self.critical_checkbox)
        layout.addLayout(meta_layout)
        # Conditions table
        cond_group = QGroupBox("Conditions")
        cond_layout = QVBoxLayout(cond_group)
        self.cond_table = QTableWidget(0, 3)
        self.cond_table.setHorizontalHeaderLabels(["Tag", "Operator", "Value"])
        cond_layout.addWidget(self.cond_table)
        btns = QHBoxLayout()
        add_btn = QPushButton("Add")
        add_btn.clicked.connect(self.add_condition)
        edit_btn = QPushButton("Edit")
        edit_btn.clicked.connect(self.edit_condition)
        del_btn = QPushButton("Delete")
        del_btn.clicked.connect(self.delete_condition)
        btns.addWidget(add_btn)
        btns.addWidget(edit_btn)
        btns.addWidget(del_btn)
        cond_layout.addLayout(btns)
        layout.addWidget(cond_group)
        # Save/cancel
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self.on_ok)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_cancel = QHBoxLayout()
        save_cancel.addWidget(save_btn)
        save_cancel.addWidget(cancel_btn)
        layout.addLayout(save_cancel)
        self.refresh_conditions()

    def refresh_conditions(self):
        self.cond_table.setRowCount(0)
        for cond in self.conditions:
            row = self.cond_table.rowCount()
            self.cond_table.insertRow(row)
            self.cond_table.setItem(row, 0, QTableWidgetItem(str(cond.get('tag', ''))))
            self.cond_table.setItem(row, 1, QTableWidgetItem(str(cond.get('operator', ''))))
            self.cond_table.setItem(row, 2, QTableWidgetItem(str(cond.get('value', ''))))

    def add_condition(self):
        # Open a dialog to add a condition with tag browse
        dlg = ConditionEditDialogQt(self.tag_manager, parent=self)
        if dlg.exec_() == QDialog.Accepted:
            cond = dlg.get_condition()
            if cond:
                self.conditions.append(cond)
                self.refresh_conditions()

    def edit_condition(self):
        row = self.cond_table.currentRow()
        if row < 0 or row >= len(self.conditions):
            return
        cond = self.conditions[row]
        dlg = ConditionEditDialogQt(self.tag_manager, condition=cond, parent=self)
        if dlg.exec_() == QDialog.Accepted:
            new_cond = dlg.get_condition()
            if new_cond:
                self.conditions[row] = new_cond
                self.refresh_conditions()

    def delete_condition(self):
        row = self.cond_table.currentRow()
        if row < 0 or row >= len(self.conditions):
            return
        del self.conditions[row]
        self.refresh_conditions()

    def load_alarm(self, alarm):
        self.name_entry.setText(alarm.get('name', ''))
        self.desc_entry.setText(alarm.get('description', ''))
        self.severity_combo.setCurrentText(alarm.get('severity', 'Info'))
        self.equipment_entry.setText(alarm.get('equipment', ''))
        self.critical_checkbox.setChecked(alarm.get('critical', False))
        self.conditions = alarm.get('conditions', [])
        self.refresh_conditions()

    def on_ok(self):
        name = self.name_entry.text().strip()
        desc = self.desc_entry.text().strip()
        if not name or not desc or not self.conditions:
            QMessageBox.critical(self, "Error", "Name, description, and at least one condition are required.")
            return
        alarm = {
            'name': name,
            'description': desc,
            'severity': self.severity_combo.currentText(),
            'equipment': self.equipment_entry.text().strip(),
            'critical': self.critical_checkbox.isChecked(),
            'conditions': self.conditions
        }
        self.alarm = alarm
        self.accept()

    def get_alarm(self):
        return self.alarm

class AlarmListDialog(QDialog):
    def __init__(self, alarm_configs, tag_manager, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Alarm List")
        self.resize(600, 400)
        self.alarm_configs = [a.copy() for a in alarm_configs] if alarm_configs else []
        self.tag_manager = tag_manager
        self.init_ui()
        self.refresh_list()

    def init_ui(self):
        layout = QVBoxLayout(self)
        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget)
        btns = QHBoxLayout()
        add_btn = QPushButton("Add")
        add_btn.clicked.connect(self.add_alarm)
        edit_btn = QPushButton("Edit")
        edit_btn.clicked.connect(self.edit_alarm)
        del_btn = QPushButton("Delete")
        del_btn.clicked.connect(self.delete_alarm)
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(add_btn)
        btns.addWidget(edit_btn)
        btns.addWidget(del_btn)
        btns.addWidget(save_btn)
        btns.addWidget(cancel_btn)
        layout.addLayout(btns)

    def refresh_list(self):
        self.list_widget.clear()
        for alarm in self.alarm_configs:
            item = QListWidgetItem(f"{alarm.get('name','')} - {alarm.get('description','')}")
            self.list_widget.addItem(item)

    def add_alarm(self):
        dlg = AlarmConfigDialog(tag_manager=self.tag_manager, parent=self)
        if dlg.exec_() == QDialog.Accepted:
            alarm = dlg.get_alarm()
            if alarm:
                self.alarm_configs.append(alarm)
                self.refresh_list()

    def edit_alarm(self):
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self.alarm_configs):
            return
        dlg = AlarmConfigDialog(alarm=self.alarm_configs[row], tag_manager=self.tag_manager, parent=self)
        if dlg.exec_() == QDialog.Accepted:
            alarm = dlg.get_alarm()
            if alarm:
                self.alarm_configs[row] = alarm
                self.refresh_list()

    def delete_alarm(self):
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self.alarm_configs):
            return
        del self.alarm_configs[row]
        self.refresh_list()

    def get_alarms(self):
        return self.alarm_configs

class FingerprintAuthDialog(QDialog):
    def __init__(self, db_settings, on_auth, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Reset Alarm - Authentication Required")
        self.db_settings = db_settings
        self.on_auth = on_auth
        self.finger_id = None
        self.authenticated = False
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Scan your finger to reset alarm"))
        scan_btn = QPushButton("Scan Finger")
        scan_btn.clicked.connect(self.scan_finger)
        layout.addWidget(scan_btn)
        self.status = QLabel("Waiting for scan...")
        layout.addWidget(self.status)
        layout.addWidget(QLabel("Or bypass with admin password:"))
        self.pw_entry = QLineEdit()
        self.pw_entry.setEchoMode(QLineEdit.Password)
        layout.addWidget(self.pw_entry)
        bypass_btn = QPushButton("Bypass")
        bypass_btn.clicked.connect(self.bypass)
        layout.addWidget(bypass_btn)

    def scan_finger(self):
        # Simulate scan
        self.finger_id = f"FINGER_{random.randint(10000,99999)}"
        self.status.setText(f"Scanned Finger ID: {self.finger_id}. Checking...")
        QTimer.singleShot(500, self.check_finger)

    def check_finger(self):
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={self.db_settings['server']};"
            f"DATABASE={self.db_settings['name']};"
            f"UID={self.db_settings['username']};"
            f"PWD={self.db_settings['password']}"
        )
        try:
            conn = pyodbc.connect(conn_str, autocommit=True)
            c = conn.cursor()
            c.execute("SELECT username, role FROM users WHERE finger_id=?", (self.finger_id,))
            row = c.fetchone()
            conn.close()
            if row and row[1] in ("admin", "maintenance"):
                self.status.setText(f"Authenticated: {row[0]} ({row[1]})")
                self.authenticated = True
                QTimer.singleShot(500, self.finish_auth)
            else:
                self.status.setText("Not authorized. Try again or use bypass.")
        except Exception as e:
            self.status.setText(f"DB error: {e}")

    def bypass(self):
        pw = self.pw_entry.text().strip()
        if not pw:
            self.status.setText("Enter admin password.")
            return
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={self.db_settings['server']};"
            f"DATABASE={self.db_settings['name']};"
            f"UID={self.db_settings['username']};"
            f"PWD={self.db_settings['password']}"
        )
        try:
            conn = pyodbc.connect(conn_str, autocommit=True)
            c = conn.cursor()
            c.execute("SELECT username, role FROM users WHERE password=? AND role='admin'", (pw,))
            row = c.fetchone()
            conn.close()
            if row:
                self.status.setText(f"Admin bypass success: {row[0]}")
                self.authenticated = True
                QTimer.singleShot(500, self.finish_auth)
            else:
                self.status.setText("Admin bypass failed. Check password.")
        except Exception as e:
            self.status.setText(f"DB error: {e}")

    def finish_auth(self):
        self.on_auth(self.authenticated)
        self.accept()

# --- New dialog for editing/adding a condition with tag browse ---
from PyQt5.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QComboBox

class ConditionEditDialogQt(QDialog):
    def __init__(self, tag_manager, condition=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Condition")
        self.tag_manager = tag_manager
        self.condition = condition or {}
        self.init_ui()
        if condition:
            self.load_condition(condition)

    def init_ui(self):
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.tag_entry = QLineEdit(self.condition.get('tag', ''))
        browse_btn = QPushButton("Browse")
        browse_btn.clicked.connect(self.browse_tag)
        row.addWidget(QLabel("Tag:"))
        row.addWidget(self.tag_entry)
        row.addWidget(browse_btn)
        layout.addLayout(row)
        op_row = QHBoxLayout()
        self.operator_combo = QComboBox()
        self.operator_combo.addItems(["==", "!=", ">", "<", ">=", "<="])
        op_row.addWidget(QLabel("Operator:"))
        op_row.addWidget(self.operator_combo)
        layout.addLayout(op_row)
        val_row = QHBoxLayout()
        self.value_entry = QLineEdit(str(self.condition.get('value', '')))
        val_row.addWidget(QLabel("Value:"))
        val_row.addWidget(self.value_entry)
        layout.addLayout(val_row)
        btns = QHBoxLayout()
        ok_btn = QPushButton("OK")
        ok_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(ok_btn)
        btns.addWidget(cancel_btn)
        layout.addLayout(btns)

    def browse_tag(self):
        tag = TagSelectorDialogQt.select_tag(self.tag_manager, self)
        if tag:
            self.tag_entry.setText(tag)

    def load_condition(self, cond):
        self.tag_entry.setText(cond.get('tag', ''))
        self.operator_combo.setCurrentText(cond.get('operator', '=='))
        self.value_entry.setText(str(cond.get('value', '')))

    def get_condition(self):
        tag = self.tag_entry.text().strip()
        operator = self.operator_combo.currentText()
        value = self.value_entry.text().strip()
        if not tag or not operator or value == '':
            return None
        return {'tag': tag, 'operator': operator, 'value': value}
