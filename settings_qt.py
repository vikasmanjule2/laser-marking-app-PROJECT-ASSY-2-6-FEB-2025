import json
import os
import pyodbc
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QTabWidget, QWidget, QFormLayout, QLineEdit, QComboBox, QPushButton, QHBoxLayout, QLabel, QSpinBox, QDoubleSpinBox, QCheckBox, QMessageBox)

SETTINGS_FILE = 'settings.json'

DEFAULT_SETTINGS = {
    'laser': {'type': 'TCP', 'ip': '192.168.3.10', 'port': 50000},
    'camera': {'type': 'TCP', 'ip': '192.168.3.21', 'port': 50010},
    'io': {'type': 'TCP', 'ip': '192.168.3.30', 'port': 502},
    'servo': {'type': 'TCP', 'interface': 'eth0'},
    'finger': {'type': 'USB', 'usb_port': 'COM3', 'ip': '', 'port': ''},
    'modbus': {
        'implementation': 'auto',  # 'python', 'cpp', or 'auto'
        'service_host': '127.0.0.1',
        'service_port': 15020,
        'poll_interval': 1.0
    },
    'analog_io': {
        'ip': '127.0.0.1',
        'port': 502,
        'poll_interval': 0.5,
        'implementation': 'python',
        'device': ''
    },
    'database': {
        'server': 'DESKTOP-T253B5U',
        'name': 'MESDB3',
        'username': 'sa2',
        'password': 'sql_123'
    },
    'savior_database': {
        'server': '',
        'name': 'SAVIOR',
        'username': 'sa',
        'password': ''
    },
    'mes': {}
}

def deep_update(d, u):
    # Recursively update dict d with values from u, but do not overwrite existing values
    for k, v in u.items():
        if isinstance(v, dict):
            d[k] = deep_update(d.get(k, {}), v)
        else:
            if k not in d:
                d[k] = v
    return d

def load_settings():
    if os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, 'r') as f:
            loaded = json.load(f)
        # Merge missing keys from DEFAULT_SETTINGS
        merged = deep_update(loaded, DEFAULT_SETTINGS.copy())
        return merged
    return DEFAULT_SETTINGS.copy()

def save_settings(settings):
    with open(SETTINGS_FILE, 'w') as f:
        json.dump(settings, f, indent=2)

def ensure_database(db_settings):
    server = db_settings['server']
    database = db_settings['name']
    username = db_settings['username']
    password = db_settings['password']
    print(f"Connecting to SQL Server: server={server}, db={database}")

    try:
        # Connection string for the target database
        target_conn_str = (
            f'DRIVER={{ODBC Driver 17 for SQL Server}};'
            f'SERVER={server};DATABASE={database};UID={username};PWD={password}'
        )

        try:
            # Try connecting to the target database
            conn = pyodbc.connect(target_conn_str, autocommit=True)
            print(f"Successfully connected to existing database '{database}'.")
        except pyodbc.Error as e:
            # If the database does not exist, create it
            if 'Cannot open database' in str(e):
                print(f"Database '{database}' not found. Attempting to create it.")
                master_conn_str = (
                    f'DRIVER={{ODBC Driver 17 for SQL Server}};'
                    f'SERVER={server};DATABASE=master;UID={username};PWD={password}'
                )
                try:
                    master_conn = pyodbc.connect(master_conn_str, autocommit=True)
                    cursor = master_conn.cursor()
                    cursor.execute(f"CREATE DATABASE [{database}]")
                    cursor.close()
                    master_conn.close()
                    print(f"Database '{database}' created successfully.")
                    # Re-establish connection to the new database
                    conn = pyodbc.connect(target_conn_str, autocommit=True)
                except pyodbc.Error as create_db_error:
                    print(f"Error creating database: {create_db_error}")
                    raise Exception(f"Could not create database '{database}'. Please check permissions or create it manually.")
            else:
                # Other connection error
                raise e

        # At this point, connection to the target database is established.
        # Now, ensure tables exist.
        cursor = conn.cursor()

        # Create 'mes_data' table if it doesn't exist
        if not cursor.tables(table='mes_data').fetchone():
            cursor.execute('''
                CREATE TABLE mes_data (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    timestamp NVARCHAR(50),
                    data NVARCHAR(MAX)
                )
            ''')
            print("Table 'mes_data' created.")

        # Create 'users' table if it doesn't exist
        if not cursor.tables(table='users').fetchone():
            cursor.execute('''
                CREATE TABLE users (
                    user_id INT IDENTITY(1,1) PRIMARY KEY,
                    username NVARCHAR(50) NOT NULL UNIQUE,
                    password NVARCHAR(255) NOT NULL,
                    role NVARCHAR(50) NOT NULL,
                    finger_id NVARCHAR(50) UNIQUE
                )
            ''')
            print("Table 'users' created.")
            # Insert default admin user with hashed password
            import hashlib
            default_admin_password = "admin123"
            hashed_password = hashlib.sha256(default_admin_password.encode()).hexdigest()
            cursor.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", ('admin', hashed_password, 'admin'))
            print("Default 'admin' user created with password 'admin123'")
            print("[WARNING] Please change the default admin password after first login!")

        # Create 'alarms_history' table if it doesn't exist
        if not cursor.tables(table='alarms_history').fetchone():
            cursor.execute('''
                CREATE TABLE alarms_history (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    name NVARCHAR(200) NOT NULL,
                    [time] DATETIME NOT NULL DEFAULT GETDATE(),
                    message NVARCHAR(MAX) NULL,
                    status NVARCHAR(50) NOT NULL,
                    severity NVARCHAR(50) NULL,
                    cleared_time DATETIME NULL
                )
            ''')
            print("Table 'alarms_history' created.")

        # Create 'event_log' table for general events if it doesn't exist
        if not cursor.tables(table='event_log').fetchone():
            cursor.execute('''
                CREATE TABLE event_log (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    event_time DATETIME NOT NULL DEFAULT GETDATE(),
                    source NVARCHAR(100) NOT NULL,
                    event_type NVARCHAR(50) NOT NULL,
                    message NVARCHAR(MAX) NULL,
                    details NVARCHAR(MAX) NULL
                )
            ''')
            print("Table 'event_log' created.")

        cursor.close()
        conn.close()
        print(f"Database '{database}' is ready.")
        return True

    except Exception as e:
        print(f"An error occurred during database setup: {e}")
        # In a GUI app, you'd show this error in a dialog
        return False

class SettingsDialogQt(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Device Communication Settings")
        self.resize(600, 400)
        self.settings = settings.copy()
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.device_tabs = {}
        for device in ['laser', 'camera', 'io', 'servo', 'finger']:
            tab = QWidget()
            form = QFormLayout(tab)
            dev_settings = self.settings.get(device, {})
            comm_type = QComboBox()
            comm_type.addItems(['TCP', 'USB'])
            comm_type.setCurrentText(dev_settings.get('type', 'TCP'))
            form.addRow("Communication Type:", comm_type)
            ip = QLineEdit(dev_settings.get('ip', ''))
            form.addRow("IP Address:", ip)
            port = QLineEdit(str(dev_settings.get('port', '')))
            form.addRow("Port:", port)
            usb_port = QLineEdit(dev_settings.get('usb_port', ''))
            form.addRow("USB Port:", usb_port)
            interface = QLineEdit(dev_settings.get('interface', ''))
            form.addRow("Interface:", interface)
            self.device_tabs[device] = {'comm_type': comm_type, 'ip': ip, 'port': port, 'usb_port': usb_port, 'interface': interface}
            self.tabs.addTab(tab, device.capitalize())
        # Modbus tab
        modbus_tab = QWidget()
        modbus_form = QFormLayout(modbus_tab)
        modbus_settings = self.settings.get('modbus', {})
        implementation = QComboBox()
        implementation.addItems(['auto', 'python', 'cpp'])
        implementation.setCurrentText(modbus_settings.get('implementation', 'auto'))
        modbus_form.addRow("Implementation:", implementation)
        service_host = QLineEdit(modbus_settings.get('service_host', '127.0.0.1'))
        modbus_form.addRow("Service Host:", service_host)
        service_port = QSpinBox()
        service_port.setRange(1, 65535)
        service_port.setValue(int(modbus_settings.get('service_port', 15020)))
        modbus_form.addRow("Service Port:", service_port)
        poll_interval = QDoubleSpinBox()
        poll_interval.setRange(0.01, 60.0)
        poll_interval.setValue(float(modbus_settings.get('poll_interval', 1.0)))
        modbus_form.addRow("Poll Interval (s):", poll_interval)
        self.modbus_tab = {'implementation': implementation, 'service_host': service_host, 'service_port': service_port, 'poll_interval': poll_interval}
        self.tabs.addTab(modbus_tab, "Modbus")
        # Analog IO tab (NEW)
        analog_tab = QWidget()
        analog_form = QFormLayout(analog_tab)
        analog_settings = self.settings.get('analog_io', {})
        analog_ip = QLineEdit(analog_settings.get('ip', '127.0.0.1'))
        analog_form.addRow("Analog IO IP:", analog_ip)
        analog_port = QSpinBox()
        analog_port.setRange(1, 65535)
        analog_port.setValue(int(analog_settings.get('port', 502)))
        analog_form.addRow("Analog IO Port:", analog_port)
        analog_poll = QDoubleSpinBox()
        analog_poll.setRange(0.01, 60.0)
        analog_poll.setDecimals(2)
        analog_poll.setSingleStep(0.05)
        analog_poll.setValue(float(analog_settings.get('poll_interval', 0.5)))
        analog_form.addRow("Analog Poll Interval (s):", analog_poll)
        analog_impl = QComboBox()
        analog_impl.addItems(['python'])
        analog_impl.setCurrentText(analog_settings.get('implementation', 'python'))
        analog_form.addRow("Analog Implementation:", analog_impl)
        analog_device = QLineEdit(analog_settings.get('device', ''))
        analog_form.addRow("Analog Device Filter:", analog_device)
        self.analog_tab = {
            'ip': analog_ip,
            'port': analog_port,
            'poll_interval': analog_poll,
            'implementation': analog_impl,
            'device': analog_device,
        }
        self.tabs.addTab(analog_tab, "Analog IO")
        # Database tab
        db_tab = QWidget()
        db_form = QFormLayout(db_tab)
        db_settings = self.settings.get('database', {})
        server = QLineEdit(db_settings.get('server', ''))
        db_form.addRow("Server:", server)
        name = QLineEdit(db_settings.get('name', ''))
        db_form.addRow("Database Name:", name)
        username = QLineEdit(db_settings.get('username', ''))
        db_form.addRow("Username:", username)
        password = QLineEdit(db_settings.get('password', ''))
        password.setEchoMode(QLineEdit.Password)
        db_form.addRow("Password:", password)
        # SAVIOR database (section divider)
        divider = QLabel("SAVIOR Database (optional)")
        divider.setStyleSheet("font-weight: bold; margin-top: 10px;")
        db_form.addRow(divider)
        savior_settings = self.settings.get('savior_database', {})
        savior_server = QLineEdit(savior_settings.get('server', ''))
        db_form.addRow("SAVIOR Server:", savior_server)
        savior_name = QLineEdit(savior_settings.get('name', 'SAVIOR'))
        db_form.addRow("SAVIOR DB Name:", savior_name)
        savior_username = QLineEdit(savior_settings.get('username', 'sa'))
        db_form.addRow("SAVIOR Username:", savior_username)
        savior_password = QLineEdit(savior_settings.get('password', ''))
        savior_password.setEchoMode(QLineEdit.Password)
        db_form.addRow("SAVIOR Password:", savior_password)
        # Test connection button for SAVIOR DB (non-invasive utility)
        test_savior_btn = QPushButton("Test SAVIOR Connection")
        test_savior_btn.clicked.connect(self._test_savior_connection)
        db_form.addRow(test_savior_btn)
        auto_start = QCheckBox("Auto-start MES client on app launch")
        auto_start.setChecked(self.settings.get('mes', {}).get('auto_start', False))
        db_form.addRow(auto_start)
        self.db_tab = {
            'server': server,
            'name': name,
            'username': username,
            'password': password,
            'auto_start': auto_start,
            'savior_server': savior_server,
            'savior_name': savior_name,
            'savior_username': savior_username,
            'savior_password': savior_password,
            'test_savior_btn': test_savior_btn,
        }
        self.tabs.addTab(db_tab, "Database")
        # MES tab (NEW)
        mes_tab = QWidget()
        mes_form = QFormLayout(mes_tab)
        mes_settings = self.settings.get('mes', {})
        mes_ip = QLineEdit(mes_settings.get('ip', ''))
        mes_form.addRow("MES IP Address:", mes_ip)
        mes_port = QSpinBox()
        mes_port.setRange(1, 65535)
        mes_port.setValue(int(mes_settings.get('port', 60000)))
        mes_form.addRow("MES Port:", mes_port)
        mes_device = QLineEdit(mes_settings.get('device_id', ''))
        mes_form.addRow("Enter Device Id:", mes_device)
        mes_auto_start = QCheckBox("Auto-start MES client on app launch")
        mes_auto_start.setChecked(mes_settings.get('auto_start', False))
        mes_form.addRow(mes_auto_start)
        self.mes_tab = {'ip': mes_ip, 'port': mes_port,'device_id': mes_device, 'auto_start': mes_auto_start}
        self.tabs.addTab(mes_tab, "MES")
        # Buttons
        btn_layout = QHBoxLayout()
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self.save_settings)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addStretch()
        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)

    def save_settings(self):
        # Save device tabs
        for device, widgets in self.device_tabs.items():
            self.settings[device] = {
                'type': widgets['comm_type'].currentText(),
                'ip': widgets['ip'].text(),
                'port': widgets['port'].text(),
                'usb_port': widgets['usb_port'].text(),
                'interface': widgets['interface'].text(),
            }
        # Save modbus tab
        self.settings['modbus'] = {
            'implementation': self.modbus_tab['implementation'].currentText(),
            'service_host': self.modbus_tab['service_host'].text(),
            'service_port': self.modbus_tab['service_port'].value(),
            'poll_interval': self.modbus_tab['poll_interval'].value(),
        }
        # Save database tab
        self.settings['database'] = {
            'server': self.db_tab['server'].text(),
            'name': self.db_tab['name'].text(),
            'username': self.db_tab['username'].text(),
            'password': self.db_tab['password'].text(),
        }
        # Save analog IO tab (NEW)
        self.settings['analog_io'] = {
            'ip': self.analog_tab['ip'].text(),
            'port': self.analog_tab['port'].value(),
            'poll_interval': self.analog_tab['poll_interval'].value(),
            'implementation': self.analog_tab['implementation'].currentText(),
            'device': self.analog_tab['device'].text(),
        }
        # Save savior database
        self.settings['savior_database'] = {
            'server': self.db_tab['savior_server'].text(),
            'name': self.db_tab['savior_name'].text(),
            'username': self.db_tab['savior_username'].text(),
            'password': self.db_tab['savior_password'].text(),
        }
        # Save MES tab
        self.settings['mes'] = {
            'ip': self.mes_tab['ip'].text(),
            'port': self.mes_tab['port'].value(),
            'device_id': self.mes_tab['device_id'].text(),
            'auto_start': self.mes_tab['auto_start'].isChecked(),
        }
        # Write to file
        try:
            with open(SETTINGS_FILE, 'w') as f:
                json.dump(self.settings, f, indent=2)
            QMessageBox.information(self, "Settings Saved", "Settings have been saved. Please restart the app for all changes to take effect.")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save settings: {e}")

    def _test_savior_connection(self):
        """Attempt to connect to SAVIOR DB using current UI values and show result."""
        try:
            server = self.db_tab['savior_server'].text().strip()
            name = self.db_tab['savior_name'].text().strip() or 'SAVIOR'
            username = self.db_tab['savior_username'].text().strip() or 'sa'
            password = self.db_tab['savior_password'].text()

            if not server:
                QMessageBox.information(self, "SAVIOR Connection", "SAVIOR server is empty. Please enter server to test.")
                return

            conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={server};DATABASE={name};UID={username};PWD={password}"
            )
            try:
                with pyodbc.connect(conn_str, timeout=3) as conn:
                    with conn.cursor() as c:
                        c.execute("SELECT 1")
                        _ = c.fetchone()
                QMessageBox.information(self, "SAVIOR Connection", "Connection successful.")
            except pyodbc.Error as e:
                QMessageBox.critical(self, "SAVIOR Connection Failed", f"Could not connect to SAVIOR DB.\n\nDetails:\n{e}")
        except Exception as ex:
            QMessageBox.critical(self, "SAVIOR Connection Error", f"Unexpected error while testing connection:\n{ex}")
