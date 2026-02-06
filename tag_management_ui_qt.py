import sys
import os
import json
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, 
    QTreeWidget, QTreeWidgetItem, QDialog, QFormLayout, QLineEdit, 
    QComboBox, QMessageBox, QHeaderView
)
from PyQt5.QtCore import QTimer, Qt
from tags import TagManager
from modbus_io_util import ModbusIOUtil



class TagEditDialogQt(QDialog):
    def __init__(self, tag_manager, mode='add', tag_address=None, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.mode = mode
        self.tag_address = tag_address

        self.setWindowTitle(f"{'Edit' if mode == 'edit' else 'Add'} Tag")
        self.setMinimumWidth(350)
        self.init_ui()

        if self.mode == 'edit' and self.tag_address:
            self.load_tag_data()

    def init_ui(self):
        layout = QVBoxLayout(self)
        form_layout = QFormLayout()

        self.name_entry = QLineEdit()
        self.address_entry = QLineEdit()
        self.type_combo = QComboBox()
        self.direction_combo = QComboBox()
        self.desc_entry = QLineEdit()

        self.type_combo.addItems([
            "Coil (00001+)",
            "Discrete Input (10001+)",
            "Input Register (30001+)",
            "Holding Register (40001+)"
        ])
        self.direction_combo.addItems(["input", "output"])

        form_layout.addRow("Name:", self.name_entry)
        form_layout.addRow("Address:", self.address_entry)
        form_layout.addRow("Type:", self.type_combo)
        form_layout.addRow("Direction:", self.direction_combo)
        form_layout.addRow("Description:", self.desc_entry)

        layout.addLayout(form_layout)

        button_layout = QHBoxLayout()
        self.ok_btn = QPushButton("OK")
        self.cancel_btn = QPushButton("Cancel")
        button_layout.addStretch()
        button_layout.addWidget(self.ok_btn)
        button_layout.addWidget(self.cancel_btn)
        layout.addLayout(button_layout)

        self.ok_btn.clicked.connect(self.on_ok)
        self.cancel_btn.clicked.connect(self.reject)

    def load_tag_data(self):
        tag = self.tag_manager.get_tag_info(self.tag_address)
        if not tag:
            QMessageBox.critical(self, "Error", f"Tag with address '{self.tag_address}' not found.")
            self.reject()
            return
        
        self.name_entry.setText(tag.get('name', ''))
        self.address_entry.setText(str(tag.get('address', '')))
        self.address_entry.setReadOnly(True) # Address is the key, should not be editable
        self.desc_entry.setText(tag.get('description', ''))
        
        type_map_rev = {
            'coil': "Coil (00001+)",
            'discrete_input': "Discrete Input (10001+)",
            'input_register': "Input Register (30001+)",
            'holding_register': "Holding Register (40001+)"
        }
        self.type_combo.setCurrentText(type_map_rev.get(tag.get('type', ''), ""))
        self.direction_combo.setCurrentText(tag.get('direction', ''))

    def on_ok(self):
        name = self.name_entry.text().strip()
        address = self.address_entry.text().strip()
        type_display = self.type_combo.currentText()
        direction = self.direction_combo.currentText()
        desc = self.desc_entry.text().strip() or None

        if not all([name, address, type_display, direction]):
            QMessageBox.warning(self, "Input Error", "Name, address, type, and direction are required.")
            return

        type_map = {
            "Coil (00001+)": "coil",
            "Discrete Input (10001+)": "discrete_input",
            "Input Register (30001+)": "input_register",
            "Holding Register (40001+)": "holding_register"
        }
        reg_type = type_map.get(type_display)

        if self.mode == 'add':
            # Type-aware duplicate validation: disallow same (type, address)
            try:
                addr_int = int(address)
            except (ValueError, TypeError):
                QMessageBox.warning(self, "Input Error", "Address must be a number.")
                return
            dup = any((t.get('address') == addr_int) and (t.get('type') == reg_type) for t in self.tag_manager.list_tags())
            if dup:
                QMessageBox.warning(self, "Input Error", f"A {reg_type} with address '{address}' already exists.")
                return
            self.tag_manager.add_tag(name, address, reg_type, desc, direction)
        else: # edit mode
            self.tag_manager.edit_tag(name, address, reg_type, desc, direction)
        
        self.accept()

class TagManagementUIQt(QWidget):
    def __init__(self, tag_manager, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.init_ui()

        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.update_tree)
        self.update_timer.start(1000) # Update every second

    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # Button layout
        button_layout = QHBoxLayout()
        self.add_btn = QPushButton("Add Tag")
        self.edit_btn = QPushButton("Edit Tag")
        self.delete_btn = QPushButton("Delete Tag")
        self.reload_btn = QPushButton("Reload Tags")
        button_layout.addWidget(self.add_btn)
        button_layout.addWidget(self.edit_btn)
        button_layout.addWidget(self.delete_btn)
        button_layout.addWidget(self.reload_btn)
        button_layout.addStretch()
        layout.addLayout(button_layout)

        # Tree widget
        self.tree = QTreeWidget()
        self.tree.setColumnCount(6)
        self.tree.setHeaderLabels(["Name", "Address", "Type", "Direction", "Description", "Value"])
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tree.header().setStretchLastSection(True)
        layout.addWidget(self.tree)

        # Connect signals
        self.add_btn.clicked.connect(self.add_tag)
        self.edit_btn.clicked.connect(self.edit_tag)
        self.delete_btn.clicked.connect(self.delete_tag)
        self.reload_btn.clicked.connect(self.reload_tags)

        self.update_tree(first_load=True)

    def update_tree(self, first_load=False):
        if first_load:
            self.tree.clear()
            tags = self.tag_manager.list_tags()
            for tag in tags:
                value = self.tag_manager.get_value(tag['address'], tag.get('type'), tag.get('device')) or "N/A"
                item = QTreeWidgetItem([
                    str(tag.get('name', '')),
                    str(tag.get('address', '')),
                    str(tag.get('type', '')),
                    str(tag.get('direction', '')),
                    str(tag.get('description', '')),
                    str(value)
                ])
                item.setData(1, Qt.UserRole, tag.get('address')) # Store address for retrieval
                self.tree.addTopLevelItem(item)
        else:
            # More efficient update: only change values
            for i in range(self.tree.topLevelItemCount()):
                item = self.tree.topLevelItem(i)
                address = item.data(1, Qt.UserRole)
                if address:
                    # Retrieve type/device from the row text
                    tag_type = item.text(2)
                    # Convert display type back to internal type if needed
                    internal_type = tag_type
                    value = self.tag_manager.get_value(address, internal_type, None) or "N/A"
                    item.setText(5, str(value))

    def add_tag(self):
        dialog = TagEditDialogQt(self.tag_manager, mode='add', parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self.tag_manager.load_tags()
            self.update_tree(first_load=True)
            QMessageBox.information(self, "Success", "Tag added successfully.")

    def edit_tag(self):
        selected = self.tree.currentItem()
        if not selected:
            QMessageBox.warning(self, "Selection Error", "Please select a tag to edit.")
            return
        
        tag_address = selected.data(1, Qt.UserRole)
        dialog = TagEditDialogQt(self.tag_manager, mode='edit', tag_address=tag_address, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self.tag_manager.load_tags()
            self.update_tree(first_load=True)
            QMessageBox.information(self, "Success", "Tag updated successfully.")

    def delete_tag(self):
        selected = self.tree.currentItem()
        if not selected:
            QMessageBox.warning(self, "Selection Error", "Please select a tag to delete.")
            return

        tag_address = selected.data(1, Qt.UserRole)
        tag_name = selected.text(0)
        reply = QMessageBox.question(self, "Confirm Deletion", 
                                     f"Are you sure you want to delete the tag '{tag_name}' ({tag_address})?",
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)

        if reply == QMessageBox.Yes:
            # Delete by name, not address
            self.tag_manager.delete_tag(tag_name)
            self.tag_manager.load_tags()
            self.update_tree(first_load=True)
            QMessageBox.information(self, "Success", "Tag deleted successfully.")

    def reload_tags(self):
        self.tag_manager.load_tags()
        self.update_tree(first_load=True)
        QMessageBox.information(self, "Reload Complete", "Tags have been reloaded from the source file.")

    def closeEvent(self, event):
        self.update_timer.stop()
        super().closeEvent(event)
class ToggleCoilsTabQt(QWidget):
    """Tab for toggling all coil tags and viewing their states."""
    def __init__(self, tag_manager, modbus_io=None, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.modbus_io = modbus_io or self._create_modbus_io()
        self.init_ui()
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.update_coil_list)
        self.update_timer.start(1000)

    def _create_modbus_io(self):
        try:
            with open('settings.json', 'r') as f:
                settings = json.load(f)
            io_settings = settings.get('io', {})
            ip = io_settings.get('ip', '127.0.0.1')
            port = int(io_settings.get('port', 502))
            return ModbusIOUtil(ip, port)
        except Exception as e:
            print(f"[ToggleCoilsTabQt] Could not load IO settings: {e}")
            return None

    def init_ui(self):
        layout = QVBoxLayout(self)
        btn_layout = QHBoxLayout()
        self.toggle_btn = QPushButton("Toggle All Coils")
        self.toggle_btn.clicked.connect(self.toggle_all_coils)
        self.all_on_btn = QPushButton("All ON")
        self.all_on_btn.clicked.connect(self.set_all_coils_on)
        self.all_off_btn = QPushButton("All OFF")
        self.all_off_btn.clicked.connect(self.set_all_coils_off)
        btn_layout.addWidget(self.toggle_btn)
        btn_layout.addWidget(self.all_on_btn)
        btn_layout.addWidget(self.all_off_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        self.coil_tree = QTreeWidget()
        self.coil_tree.setColumnCount(3)
        self.coil_tree.setHeaderLabels(["Name", "Address", "Value"])
        self.coil_tree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.coil_tree.header().setStretchLastSection(True)
        layout.addWidget(self.coil_tree)
        self.update_coil_list()

    def set_all_coils_on(self):
        self._set_all_coils(True)

    def set_all_coils_off(self):
        self._set_all_coils(False)

    def _set_all_coils(self, value):
        if not self.modbus_io:
            QMessageBox.critical(self, "Modbus Error", "ModbusIOUtil is not available. Cannot write to coils.")
            return
        coil_tags = [tag for tag in self.tag_manager.list_tags() if tag.get('type') == 'coil']
        if not coil_tags:
            QMessageBox.information(self, "No Coils", "No coil tags found.")
            return
        failed = []
        for tag in coil_tags:
            address = tag['address']
            ok = self.modbus_io.write_output(int(address), value)
            if not ok:
                failed.append(str(address))
            self.tag_manager.set_value_typed(address, 'coil', tag.get('device'), value)
        self.update_coil_list()
        if failed:
            QMessageBox.warning(self, "Set Result", f"Failed to write to coils: {', '.join(failed)}")
        else:
            QMessageBox.information(self, "Set Result", f"All coil tags set to {'ON' if value else 'OFF'}.")

    def update_coil_list(self):
        self.coil_tree.clear()
        coil_tags = [tag for tag in self.tag_manager.list_tags() if tag.get('type') == 'coil']
        for tag in coil_tags:
            value = self.tag_manager.get_value(tag['address'], 'coil', tag.get('device'))
            value_str = str(value) if value is not None else "N/A"
            item = QTreeWidgetItem([
                str(tag.get('name', '')),
                str(tag.get('address', '')),
                value_str
            ])
            self.coil_tree.addTopLevelItem(item)

    def toggle_all_coils(self):
        if not self.modbus_io:
            QMessageBox.critical(self, "Modbus Error", "ModbusIOUtil is not available. Cannot write to coils.")
            return
        coil_tags = [tag for tag in self.tag_manager.list_tags() if tag.get('type') == 'coil']
        if not coil_tags:
            QMessageBox.information(self, "No Coils", "No coil tags found.")
            return
        any_off = any(not self.tag_manager.get_value(tag['address'], 'coil', tag.get('device')) for tag in coil_tags)
        new_value = True if any_off else False
        failed = []
        for tag in coil_tags:
            address = tag['address']
            ok = self.modbus_io.write_output(int(address), new_value)
            if not ok:
                failed.append(str(address))
            self.tag_manager.set_value_typed(address, 'coil', tag.get('device'), new_value)
        self.update_coil_list()
        if failed:
            QMessageBox.warning(self, "Toggle Result", f"Failed to write to coils: {', '.join(failed)}")
        else:
            QMessageBox.information(self, "Toggle Result", f"All coil tags set to {'ON' if new_value else 'OFF'}.")

# Example usage:
if __name__ == '__main__':
    app = QApplication(sys.argv)
    # This requires a 'tags.json' file in the same directory to run
    if not os.path.exists('tags.json'):
        with open('tags.json', 'w') as f:
            json.dump([], f)
            
    tag_manager = TagManager()
    main_win = TagManagementUIQt(tag_manager)
    main_win.show()
    sys.exit(app.exec_())
