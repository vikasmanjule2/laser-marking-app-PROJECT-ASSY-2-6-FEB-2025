import os
import json
import zlib
import base64
import sqlite3
import pyodbc
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QLineEdit, QComboBox, QSpinBox, QGroupBox, QMessageBox, QListWidget, QFormLayout, QDialog, QDialogButtonBox, QFileDialog, QInputDialog
)
from PyQt5.QtCore import Qt

LABEL_CONFIG_FILE = 'label_design_config.json'
SETTINGS_FILE = 'settings.json'
MES_TABLE = 'mes_data_structured'
try:
    from PyQt5.QtWidgets import QSplitter, QWidget,QSizePolicy
    from PyQt5.QtCore import Qt
except Exception:
    pass
def get_sqlserver_conn_str():
    with open(SETTINGS_FILE, 'r') as f:
        settings = json.load(f)
    db = settings['database']
    return (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={db['server']};DATABASE={db['name']};UID={db['username']};PWD={db['password']}"
    )

class LabelDesignTabUIQt(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_app = parent  # Store reference to main app
        self.current_user = None
        self.user_role = None
        self.models = []
        self.selected_model_idx = None
        
        # Initialize UI
        self.init_ui()
        
        # Set initial user info if parent has it
        if hasattr(parent, 'current_user') and hasattr(parent, 'user_role'):
            self.set_user_info(parent.current_user, parent.user_role)
        
        try:
            self.load_config(check_access=False)  # No access check during initialization
            if self.models:
                self.model_table.selectRow(0)
                self.model_table.setFocus()
                self.on_model_select()
        except Exception as e:
            QMessageBox.warning(self, 'Error', f'Error loading config: {str(e)}')
            
    def set_user_info(self, username, role):
        """Set the current user information and update UI accordingly"""
        self.current_user = username
        self.user_role = role.lower() if role else None
        print(f"[DEBUG] Label Design Tab - User set: {username} ({role})")
        
        # Update UI based on user role
        if hasattr(self, '_update_button_permissions'):
            is_admin = self.user_role in ['admin', 'engineer']
            self._update_button_permissions(is_admin)

    def init_ui(self):
        self.setStyleSheet("""
            QWidget {
                font-family: 'Segoe UI', sans-serif;
                font-size: 11pt;
            }
    
            QGroupBox {
                border: 1px solid #c0c0c0;
                border-radius: 5px;
                margin-top: 10px;
            }
    
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 5px;
                background-color: #e0f0ff;
                color: #003366;
                font-weight: bold;
            }
    
            QLineEdit {
                border: 1px solid #a0a0a0;
                border-radius: 4px;
                padding: 4px;
                background-color: #ffffff;
            }
    
            QPushButton {
                background-color: #007acc;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 6px 12px;
            }
    
            QPushButton:hover {
                background-color: #005fa3;
            }
    
            QPushButton:pressed {
                background-color: #004b82;
            }
    
            QTableWidget {
                background-color: #f9f9f9;
                alternate-background-color: #e6f2ff;
                border: 1px solid #c0c0c0;
                selection-background-color: #cceeff;
                gridline-color: #ccc;
            }
    
            QHeaderView::section {
                background-color: #d6eaff;
                border: 1px solid #bbb;
                padding: 4px;
                font-weight: bold;
            }
    
            QLabel {
                font-weight: bold;
                color: #333;
            }

            QTableWidget::item:selected {
                background-color: #cceeff;
                color: black;
            }
        """)
    
        main_layout = QHBoxLayout(self)
    
        # ---------------- Left Panel: Model List ----------------
        left_layout = QVBoxLayout()
    
        # Model table
        self.model_table = QTableWidget(0, 2)
        self.model_table.setHorizontalHeaderLabels(['Model Name', 'Region Code'])
        self.model_table.horizontalHeader().setStretchLastSection(True)
        self.model_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.model_table.setSelectionMode(QTableWidget.SingleSelection)
        self.model_table.itemSelectionChanged.connect(self.on_model_select)
    
        left_layout.addWidget(QLabel('Models'))
        left_layout.addWidget(self.model_table)
    
        # Model buttons
        btn_row = QHBoxLayout()
        self.add_btn = QPushButton('Add Model')
        self.add_btn.clicked.connect(self.add_model)
    
        self.del_btn = QPushButton('Delete Model')
        self.del_btn.clicked.connect(self.delete_model)
    
        self.rename_btn = QPushButton('Rename Model')
        self.rename_btn.clicked.connect(self.rename_model)
    
        for b in (self.add_btn, self.del_btn, self.rename_btn):
            b.setMinimumWidth(100)
            btn_row.addWidget(b)
    
        left_layout.addLayout(btn_row)
        main_layout.addLayout(left_layout, 1)
    
        # ---------------- Right Panel with Splitter ----------------
        right_layout = QHBoxLayout()
        splitter = QSplitter(Qt.Horizontal)
    
        # ---- Form Group: Label Design Fields ----
        form_group = QGroupBox('Label Design Fields')
        form_layout = QFormLayout()
        self.fields = {}
    
        for label, key in [
            ('Job Number', 'job_number'),
            ('Cross Job Number', 'cross_job_number'),
            ('Label Design Name', 'label_name'),
            ('Label Width (mm)', 'label_width'),
            ('Label Height (mm)', 'label_height'),
            ('Home Position (Black)', 'home_pos_black'),
            ('Cutting Position (Black)', 'cut_pos_black'),
            ('Home Position (White)', 'home_pos_white'),
            ('Cutting Position (White)', 'cut_pos_white'),
            ('Bin Output Address', 'bin_output_addr'),
            ('Cutter Output Address', 'cutter_output_addr'),
            ('Region Code', 'region_code'),
            ('Laser Mark Command', 'laser_mark_trigger')
        ]:
            entry = QLineEdit()
            entry.setPlaceholderText(label)
            form_layout.addRow(label + ":", entry)
            self.fields[key] = entry
    
        form_group.setLayout(form_layout)
    
        # ---- Camera Group ----
        camera_group = QGroupBox('Camera Command Settings')
        camera_layout = QFormLayout()
        self.camera_fields = {}
    
        for label, key in [
            ('Trigger Command', 'trigger_cmd'),
            ('Cam Prog cmd for Data', 'cam_prog_cmd_for_data'),
            ('Cam Prog cmd for Present', 'cam_prog_cmd_for_present'),
            ('Cross Command (NG)', 'cross_cmd')
        ]:
            entry = QLineEdit()
            entry.setPlaceholderText(label)
            camera_layout.addRow(label + ":", entry)
            self.camera_fields[key] = entry
    
        camera_group.setLayout(camera_layout)
    
        # ---- Placeholders Group ----
        placeholder_group = QGroupBox('Variable Placeholders (MES Columns)')
        place_holder_layout = QVBoxLayout()
    
        self.placeholder_table = QTableWidget(0, 4)
        self.placeholder_table.setHorizontalHeaderLabels(['ID', 'MES Column', 'Trim Start', 'Trim End'])
        self.placeholder_table.horizontalHeader().setStretchLastSection(True)
        place_holder_layout.addWidget(self.placeholder_table)
    
        # Placeholder buttons
        ph_btn_row = QHBoxLayout()
        self.add_ph_btn = QPushButton('Add Placeholder')
        self.add_ph_btn.clicked.connect(self.add_var_placeholder)
        self.del_ph_btn = QPushButton('Delete Selected')
        self.del_ph_btn.clicked.connect(self.delete_var_placeholder)
        ph_btn_row.addWidget(self.add_ph_btn)
        ph_btn_row.addWidget(self.del_ph_btn)
        place_holder_layout.addLayout(ph_btn_row)
    
        # Save/Load and SQL buttons
        btn_row2 = QHBoxLayout()
        self.save_btn = QPushButton('Save Config')
        self.save_btn.clicked.connect(self.save_config)
        self.load_btn = QPushButton('Load Config')
        self.load_btn.clicked.connect(self.load_config)
    
        self.save_to_sql_btn = QPushButton('Save to SQL')
        self.save_to_sql_btn.clicked.connect(self.save_config_to_sql)
        self.load_from_sql_btn = QPushButton('Load from SQL')
        self.load_from_sql_btn.clicked.connect(self.load_config_from_sql)
    
        for b in (self.save_btn, self.load_btn, self.save_to_sql_btn, self.load_from_sql_btn):
            b.setMinimumWidth(100)
            btn_row2.addWidget(b)
    
        place_holder_layout.addLayout(btn_row2)
    
        # Preview
        preview_group = QGroupBox('Label Preview')
        preview_layout = QVBoxLayout()
        self.preview_label = QLabel('[Label Preview Here]')
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setStyleSheet(
            'background: #f0f0f0; border: 1px solid #ccc; min-height: 150px; font-size: 13px; color: #333;'
        )
        preview_layout.addWidget(self.preview_label)
        preview_group.setLayout(preview_layout)
    
        place_holder_layout.addWidget(preview_group)
        placeholder_group.setLayout(place_holder_layout)
    
        # ---- Add to splitter ----
        splitter.addWidget(form_group)
        splitter.addWidget(camera_group)
        splitter.addWidget(placeholder_group)
    
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setStretchFactor(2, 3)
        splitter.setHandleWidth(6)
    
        try:
            splitter.setCollapsible(0, False)
            splitter.setCollapsible(1, False)
            splitter.setCollapsible(2, False)
        except Exception:
            pass
    
        splitter.setSizes([400, 300, 400])
        splitter.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    
        # Add right layout with splitter
        right_layout.addWidget(splitter)
        main_layout.addLayout(right_layout, 3)
    
    

    def add_model(self):
        # Check admin access
        if not self._check_admin_access():
            self._show_access_denied()
            return
            
        # Show dialog to get model name and region code
        dialog = QDialog(self)
        dialog.setWindowTitle('Add New Model')
        layout = QFormLayout(dialog)
        
        name_edit = QLineEdit()
        region_edit = QLineEdit()
        
        layout.addRow('Model Name:', name_edit)
        layout.addRow('Region Code:', region_edit)
        
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        
        if dialog.exec_() == QDialog.Accepted and name_edit.text().strip():
            new_model = {
                'job_number': '', 'label_name': name_edit.text().strip(), 
                'region_code': region_edit.text().strip(),
                'label_width': '', 'label_height': '',
                'home_pos_black': '', 'cut_pos_black': '', 
                'home_pos_white': '', 'cut_pos_white': '',
                'bin_output_addr': '', 'cutter_output_addr': '',
                'placeholders': [], 'camera': {}, 'label_present_check_cmd': '',
                'cross_command': '',
            }
            self.models.append(new_model)
            self.update_model_table()
            self.model_table.selectRow(len(self.models) - 1)
            self.on_model_select()

    def delete_model(self):
        # Check admin access
        if not self._check_admin_access():
            self._show_access_denied()
            return
            
        selected = self.model_table.selectedItems()
        if not selected:
            QMessageBox.warning(self, 'No Selection', 'Please select a model to delete.')
            return
            
        idx = selected[0].row()
        if 0 <= idx < len(self.models):
            reply = QMessageBox.question(
                self, 'Confirm Delete', 
                f'Are you sure you want to delete model: {self.models[idx].get("label_name", "")}?',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                self.models.pop(idx)
                self.update_model_table()
                self.selected_model_idx = None
                self.clear_fields()
                self.placeholder_table.setRowCount(0)
                
                # Select the next or previous item if available
                if self.model_table.rowCount() > 0:
                    new_idx = min(idx, self.model_table.rowCount() - 1)
                    self.model_table.selectRow(new_idx)
                    self.model_table.setFocus()
                    self.on_model_select()

    def rename_model(self):
        # Check admin access
        if not self._check_admin_access():
            self._show_access_denied()
            return
            
        selected = self.model_table.selectedItems()
        if not selected:
            QMessageBox.warning(self, 'No Selection', 'Please select a model to rename.')
            return
            
        idx = selected[0].row()
        if 0 <= idx < len(self.models):
            model = self.models[idx]
            current_name = model.get('label_name', f'Model {idx+1}')
            current_region = model.get('region_code', '')
            
            # Create dialog with both name and region
            dialog = QDialog(self)
            dialog.setWindowTitle('Edit Model')
            layout = QFormLayout(dialog)
            
            name_edit = QLineEdit(current_name)
            region_edit = QLineEdit(current_region)
            
            layout.addRow('Model Name:', name_edit)
            layout.addRow('Region Code:', region_edit)
            
            buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addRow(buttons)
            
            if dialog.exec_() == QDialog.Accepted and name_edit.text().strip():
                model['label_name'] = name_edit.text().strip()
                model['region_code'] = region_edit.text().strip()
                self.update_model_table()
                self.model_table.selectRow(idx)
                self.model_table.setFocus()
                self.save_current_model()

    def update_model_table(self):
        self.model_table.setRowCount(len(self.models))
        for i, model in enumerate(self.models):
            name_item = QTableWidgetItem(model.get('label_name', f'Model {i+1}'))
            region_item = QTableWidgetItem(model.get('region_code', ''))
            self.model_table.setItem(i, 0, name_item)
            self.model_table.setItem(i, 1, region_item)
    
    def on_model_select(self):
        self.save_current_model()
        selected = self.model_table.selectedItems()
        if not selected:
            self.selected_model_idx = None
            self.clear_fields()
            self.placeholder_table.setRowCount(0)
            for entry in self.camera_fields.values():
                entry.setText('')
            return
            
        idx = selected[0].row()
        if idx < 0 or idx >= len(self.models):
            return
            
        self.selected_model_idx = idx
        model = self.models[idx]
        for key, entry in self.fields.items():
            entry.setText(str(model.get(key, '')))
        self.placeholder_table.setRowCount(0)
        for f in model.get('placeholders', []):
            row = self.placeholder_table.rowCount()
            self.placeholder_table.insertRow(row)
            self.placeholder_table.setItem(row, 0, QTableWidgetItem(str(f.get('id',''))))
            self.placeholder_table.setItem(row, 1, QTableWidgetItem(str(f.get('col_name',''))))
            self.placeholder_table.setItem(row, 2, QTableWidgetItem(str(f.get('trim_start',0))))
            self.placeholder_table.setItem(row, 3, QTableWidgetItem(str(f.get('trim_end',1))))
        # Load camera fields
        for key, entry in self.camera_fields.items():
            entry.setText(str(model.get('camera', {}).get(key, '')))
        self.update_preview()

    def clear_fields(self):
        for entry in self.fields.values():
            entry.setText('')
        for entry in self.camera_fields.values():
            entry.setText('')

    def get_mes_columns(self):
        try:
            conn_str = get_sqlserver_conn_str()
            conn = pyodbc.connect(conn_str, autocommit=True)
            c = conn.cursor()
            c.execute(f"SELECT TOP 1 * FROM {MES_TABLE}")
            columns = [column[0] for column in c.description if column[0] != 'id']
            conn.close()
            return columns
        except Exception:
            return []

    def add_var_placeholder(self):
        # Check admin access
        if not self._check_admin_access():
            self._show_access_denied()
            return
            
        if self.selected_model_idx is None:
            QMessageBox.warning(self, 'No Model Selected', 'Select a model first.')
            return
        mes_columns = self.get_mes_columns()
        if not mes_columns:
            QMessageBox.critical(self, 'MES Columns', 'Could not load MES columns from database.')
            return
        dialog = QDialog(self)
        dialog.setWindowTitle('Add MES Placeholder')
        layout = QFormLayout(dialog)
        id_edit = QLineEdit()
        id_edit.setText(f"{self.placeholder_table.rowCount():03d}")
        col_combo = QComboBox()
        col_combo.addItems(mes_columns)
        trim_start = QSpinBox()
        trim_start.setRange(0, 100)
        trim_end = QSpinBox()
        trim_end.setRange(1, 100)
        trim_end.setValue(1)
        layout.addRow('Placeholder ID (3 digits):', id_edit)
        layout.addRow('MES Column:', col_combo)
        layout.addRow('Trim Start:', trim_start)
        layout.addRow('Trim End:', trim_end)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        layout.addRow(btns)
        btns.accepted.connect(dialog.accept)
        btns.rejected.connect(dialog.reject)
        if dialog.exec_() == QDialog.Accepted:
            id_str = id_edit.text().strip()
            col_name = col_combo.currentText()
            t_start = trim_start.value()
            t_end = trim_end.value()
            # Check for duplicate ID
            for row in range(self.placeholder_table.rowCount()):
                if self.placeholder_table.item(row, 0).text() == id_str:
                    QMessageBox.critical(self, 'Duplicate ID', f'ID {id_str} already exists.')
                    return
            row = self.placeholder_table.rowCount()
            self.placeholder_table.insertRow(row)
            self.placeholder_table.setItem(row, 0, QTableWidgetItem(id_str))
            self.placeholder_table.setItem(row, 1, QTableWidgetItem(col_name))
            self.placeholder_table.setItem(row, 2, QTableWidgetItem(str(t_start)))
            self.placeholder_table.setItem(row, 3, QTableWidgetItem(str(t_end)))
            self.save_current_model()
            self.on_model_select()

    def delete_var_placeholder(self):
        # Check admin access
        if not self._check_admin_access():
            self._show_access_denied()
            return
            
        try:
           selected = self.placeholder_table.selectedItems()
           if not selected:
               QMessageBox.warning(self, 'No Selection', 'Select a placeholder to remove.')
               return
           rows = set(item.row() for item in selected)
           for row in sorted(rows, reverse=True):
               self.placeholder_table.removeRow(row)
           self.save_current_model()
           self.on_model_select()
        except Exception as e:
            QMessageBox.critical(self, 'Error', f'Failed to delete config: {e}')           

    def save_config(self):
        # Check admin access
        if not self._check_admin_access():
            self._show_access_denied()
            return
            
        self.save_current_model()
        try:
            with open(LABEL_CONFIG_FILE, 'w') as f:
                json.dump(self.models, f, indent=2)
            QMessageBox.information(self, 'Saved', 'Label design config saved!')
        except Exception as e:
            QMessageBox.critical(self, 'Error', f'Failed to save config: {e}')

    def load_config(self, check_access=True):
        # Check admin access only when called from button (not during initialization)
        if check_access and not self._check_admin_access():
            self._show_access_denied()
            return
            
        try:
            if os.path.exists(LABEL_CONFIG_FILE):
                with open(LABEL_CONFIG_FILE, 'r') as f:
                    self.models = json.load(f)
                self.update_model_table()
                if self.models:
                    self.model_table.selectRow(0)
                    self.model_table.setFocus()
                    self.on_model_select()
                self.selected_model_idx = None
                self.clear_fields()
                self.placeholder_table.setRowCount(0)
        except Exception as e:
            QMessageBox.critical(self, 'Error', f'Failed to load config: {e}')

    def save_current_model(self):
        if self.selected_model_idx is None:
            return
        try:    
            model = self.models[self.selected_model_idx]
            for key, entry in self.fields.items():
                model[key] = entry.text()
            model['placeholders'] = []
            for row in range(self.placeholder_table.rowCount()):
                model['placeholders'].append({
                    'id': self.placeholder_table.item(row, 0).text(),
                    'col_name': self.placeholder_table.item(row, 1).text(),
                    'trim_start': int(self.placeholder_table.item(row, 2).text()),
                    'trim_end': int(self.placeholder_table.item(row, 3).text())
                })
        # Save camera fields
            model['camera'] = {}
            for key, entry in self.camera_fields.items():
                model['camera'][key] = entry.text()

        except Exception as e:
            print(f"[ERROR] Failed to save model: {e}")


    def update_preview(self):
        # Simple preview: show job number, label name, and placeholders
        if self.selected_model_idx is None or self.selected_model_idx >= len(self.models):
            self.preview_label.setText('[Label Preview Here]')
            return
        model = self.models[self.selected_model_idx]
        text = f"Job: {model.get('job_number','')}\nLabel: {model.get('label_name','')}\nFields: "
        text += ', '.join(f["id"] for f in model.get('placeholders', []))
        self.preview_label.setText(text)

    def _create_label_config_table(self):
        """Create label_design_config table if it doesn't exist"""
        try:
            conn_str = get_sqlserver_conn_str()
            conn = pyodbc.connect(conn_str, autocommit=True)
            cursor = conn.cursor()
            
            # Check if table exists
            cursor.execute("""
                SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES 
                WHERE TABLE_NAME = 'label_design_config'
            """)
            
            if cursor.fetchone()[0] == 0:
                # Create table
                cursor.execute("""
                    CREATE TABLE [dbo].[label_design_config] (
                        [id] [int] IDENTITY(1,1) NOT NULL PRIMARY KEY,
                        [config_data] [nvarchar](max) NOT NULL,
                        [created_at] [datetime] NOT NULL DEFAULT (getdate()),
                        [updated_at] [datetime] NOT NULL DEFAULT (getdate())
                    )
                """)
                print("[INFO] label_design_config table created successfully")
            else:
                print("[INFO] label_design_config table already exists")
                
            conn.close()
            
        except Exception as e:
            print(f"[ERROR] Failed to create label_design_config table: {e}")

    # def save_config_to_sql(self):
    #     """Save current label_design_config.json to SQL database"""
    #     try:
    #         # Save current model first
    #         self.save_current_model()
            
    #         # Create table if not exists
    #         self._create_label_config_table()
            
    #         # Convert models to JSON string
    #         config_json = json.dumps(self.models, indent=2,ensure_ascii = False)
    #         compressed_json = zlib.compress(config_json.encode('utf-8'))
    #         conn_str = get_sqlserver_conn_str()
    #         conn = pyodbc.connect(conn_str, autocommit=True)
    #         cursor = conn.cursor()

    #         store_compressed  = base64.b64encode(compressed_json).decode('ascii')
            
    #         # Clear existing config and insert new one
    #         cursor.execute("DELETE FROM label_design_config")
    #         cursor.execute("""
    #             INSERT INTO label_design_config (config_data, updated_at) 
    #             VALUES (?, getdate())
    #         """, (store_compressed,))
            
    #         conn.close()
            
    #         QMessageBox.information(self, 'Success', 'Label design config saved to SQL database successfully!')
            
    #     except Exception as e:
    #         QMessageBox.critical(self, 'Error', f'Failed to save config to SQL: {e}')

    # def load_config_from_sql(self):
    #     """Load label design config from SQL database to JSON file"""
    #     try:
    #         # Create table if not exists
    #         self._create_label_config_table()
            
    #         conn_str = get_sqlserver_conn_str()
    #         conn = pyodbc.connect(conn_str, autocommit=True)
    #         cursor = conn.cursor()
            
    #         # Get latest config from SQL
    #         cursor.execute("""
    #             SELECT TOP 1 config_data 
    #             FROM label_design_config 
    #             ORDER BY updated_at DESC
    #         """)
            
    #         row = cursor.fetchone()
    #         if not row:
    #             QMessageBox.warning(self, 'No Data', 'No label design config found in SQL database.')
    #             conn.close()
    #             return
            
    #         config_json = row[0]
    #         decode_base64_data = base64.b64decode(config_json)
    #         decrompress_config_json = zlib.decompress(decode_base64_data.decode('ascii'))
    #         conn.close()
            
    #         # Debug: Show what we got from SQL
    #         print(f"[DEBUG] Retrieved from SQL: {len(decrompress_config_json)} characters")
    #         print(f"[DEBUG] First 200 chars: {decrompress_config_json[:200]}")
            
    #         # Parse JSON and update models
    #         loaded_models = json.loads(decrompress_config_json)
    #         print(f"[DEBUG] Parsed {len(loaded_models)} models from SQL")
            
    #         # Clear current models and load from SQL
    #         self.models.clear()
    #         self.models.extend(loaded_models)
            
    #         # Force save to JSON file with explicit encoding
    #         with open(LABEL_CONFIG_FILE, 'w', encoding='utf-8') as f:
    #             json.dump(self.models, f, indent=2, ensure_ascii=False)
            
    #         print(f"[DEBUG] Saved {len(self.models)} models to JSON file")
            
    #         # Force UI refresh
    #         self.selected_model_idx = None
    #         self.clear_fields()
    #         self.placeholder_table.setRowCount(0)
    #         self.update_model_table()
            
    #         if self.models:
    #             self.model_table.selectRow(0)
    #             self.model_table.setFocus()
    #             self.on_model_select()
            
    #         QMessageBox.information(self, 'Success', f'Loaded {len(self.models)} models from SQL database successfully!')
            
    #     except Exception as e:
    #         print(f"[ERROR] Load from SQL failed: {e}")
    #         QMessageBox.critical(self, 'Error', f'Failed to load config from SQL: {e}') 


    def compress_data(self, data):
        """Compress JSON data for storage"""
        try:
            json_str = json.dumps(data, ensure_ascii=False)
            compressed = zlib.compress(json_str.encode('utf-8'))
            return base64.b64encode(compressed).decode('ascii')
        except Exception as e:
            print(f"Compression error: {str(e)}")
            return None

    def decompress_data(self, compressed_str):
        """Decompress data from storage"""
        if not compressed_str:
            return None
        try:
            compressed = base64.b64decode(compressed_str)
            json_str = zlib.decompress(compressed).decode('utf-8')
            return json.loads(json_str)
        except Exception as e:
            print(f"Decompression error: {str(e)}")
            return None
    
    def save_config_to_sql(self):
        """Save current label_design_config.json to SQL database with compression"""
        # Check admin access
        if not self._check_admin_access():
            self._show_access_denied()
            return
            
        try:
            self.save_current_model()
            self._create_label_config_table()
            
            # Compress the data before saving
            compressed_data = self.compress_data(self.models)
            if compressed_data is None:
                raise Exception("Failed to compress data")
                
            conn_str = get_sqlserver_conn_str()
            conn = pyodbc.connect(conn_str, autocommit=True)
            cursor = conn.cursor()
            
            cursor.execute("DELETE FROM label_design_config")
            cursor.execute("""
                INSERT INTO label_design_config (config_data, updated_at) 
                VALUES (?, getdate())
            """, (compressed_data,))
            
            conn.close()
            QMessageBox.information(self, 'Success', 'Label design config saved to SQL database successfully!')
            
        except Exception as e:
            QMessageBox.critical(self, 'Error', f'Failed to save config to SQL: {e}')
    
    def load_config_from_sql(self):
        """Load label design config from SQL database with decompression"""
        # Check admin access
        if not self._check_admin_access():
            self._show_access_denied()
            return
            
        try:
            self._create_label_config_table()
            
            conn_str = get_sqlserver_conn_str()
            conn = pyodbc.connect(conn_str, autocommit=True)
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT TOP 1 config_data 
                FROM label_design_config 
                ORDER BY updated_at DESC
            """)
            
            row = cursor.fetchone()
            if not row:
                QMessageBox.warning(self, 'No Data', 'No label design config found in SQL database.')
                conn.close()
                return
            
            # Decompress the data
            compressed_data = row[0]
            loaded_models = self.decompress_data(compressed_data)
            if loaded_models is None:
                raise Exception("Failed to decompress data")
                
            conn.close()
            
            # Update models and UI
            self.models.clear()
            self.models.extend(loaded_models)
            
            # Save to JSON file
            with open(LABEL_CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.models, f, indent=2, ensure_ascii=False)
            
            # Refresh UI
            self.selected_model_idx = None
            self.clear_fields()
            self.placeholder_table.setRowCount(0)
            self.update_model_table()
            
            if self.models:
                self.model_table.selectRow(0)
                self.model_table.setFocus()
                self.on_model_select()
                
            QMessageBox.information(self, 'Success', f'Loaded {len(self.models)} models from SQL database successfully!')
            
        except Exception as e:
            print(f"[ERROR] Load from SQL failed: {e}")
            QMessageBox.critical(self, 'Error', f'Failed to load config from SQL: {e}')

    def _update_button_permissions(self, is_admin):
        """Update button permissions based on user role"""
        try:
            # List of buttons that should only be enabled for admin users
            admin_only_buttons = [
                self.add_btn, self.del_btn, self.rename_btn,
                self.add_ph_btn, self.del_ph_btn,
                self.save_btn, self.save_to_sql_btn
            ]
            
            for button in admin_only_buttons:
                if hasattr(self, button.objectName()) or button:
                    button.setEnabled(is_admin)
                    if not is_admin:
                        button.setToolTip("Admin access required")
                    else:
                        button.setToolTip("")
                        
        except Exception as e:
            print(f"[ERROR] Failed to update button permissions in label design tab: {e}")

    def set_user_info(self, username, role):
        """Set the current user information and update UI accordingly"""
        self.current_user = username
        self.user_role = role.lower()
        self._update_button_permissions(self.user_role in ['admin', 'engineer'])
        print(f"[DEBUG] User info set - Username: {username}, Role: {role}")

    def _check_admin_access(self):
        """Check if current user has admin or engineer role"""
        try:
            # First try to get role from parent_app.user_role (direct attribute)
            if hasattr(self, 'parent_app') and self.parent_app:
                # Check both possible locations for the role
                if hasattr(self.parent_app, 'user_role'):
                    user_role = str(self.parent_app.user_role).lower()
                elif hasattr(self.parent_app, 'current_user') and hasattr(self.parent_app.current_user, 'get'):
                    user_role = str(self.parent_app.current_user.get('role', '')).lower()
                else:
                    return False
                    
                # Debug output (can be removed after testing)
                print(f"[DEBUG] User role: {user_role}")
                
                # Check if user has required role
                return user_role in ['admin', 'engineer']
            return False
        except Exception as e:
            print(f"[ERROR] Error checking admin access: {e}")
            return False

    def _show_access_denied(self):
        """Show access denied message"""
        QMessageBox.warning(
            self, 
            "Access Denied", 
            "Only Administrators and Engineers can modify label design configurations.\n\nCurrent action requires elevated privileges."
        )