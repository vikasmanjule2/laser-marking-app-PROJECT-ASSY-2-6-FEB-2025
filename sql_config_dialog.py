import json
import pyodbc
import subprocess
import socket
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, 
                             QPushButton, QLabel, QComboBox, QMessageBox, QProgressBar)
from PyQt5.QtCore import Qt, QTimer
from database_utils import (
    get_database_settings, update_database_settings
)

class SQLConfigDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("SQL Server Configuration")
        self.setModal(True)
        self.setFixedSize(520, 520)
        
        self.init_ui()
        self.load_current_settings()
        self.populate_server_list()
        
    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # Title
        title = QLabel("Configure SQL Server Connection")
        title.setStyleSheet("font-size: 16px; font-weight: bold; margin-bottom: 15px; color: #2c3e50;")
        layout.addWidget(title)
        
        # Description
        desc = QLabel("Database connection failed. Please configure your SQL Server settings:")
        desc.setWordWrap(True)
        desc.setStyleSheet("color: #7f8c8d; margin-bottom: 10px;")
        layout.addWidget(desc)
        
        # Form
        form_layout = QFormLayout()
        
        # Server selection
        self.server_combo = QComboBox()
        self.server_combo.setEditable(True)
        self.server_combo.setMinimumWidth(300)
        self.server_combo.setStyleSheet("QComboBox { padding: 5px; border: 1px solid #bdc3c7; border-radius: 3px; }")
        form_layout.addRow("Server:", self.server_combo)
        
        # Database name
        self.db_name = QLineEdit("MESDB3")
        self.db_name.setStyleSheet("QLineEdit { padding: 5px; border: 1px solid #bdc3c7; border-radius: 3px; }")
        form_layout.addRow("Database:", self.db_name)
        
        # Username
        self.username = QLineEdit("sa")
        self.username.setStyleSheet("QLineEdit { padding: 5px; border: 1px solid #bdc3c7; border-radius: 3px; }")
        form_layout.addRow("Username:", self.username)
        
        # Password
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setStyleSheet("QLineEdit { padding: 5px; border: 1px solid #bdc3c7; border-radius: 3px; }")
        form_layout.addRow("Password:", self.password)
        
        layout.addLayout(form_layout)
        
        # Test connection button
        self.test_btn = QPushButton("Test Connection")
        self.test_btn.setStyleSheet("""
            QPushButton {
                background-color: #3498db;
                color: white;
                padding: 8px 16px;
                border: none;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
            QPushButton:disabled {
                background-color: #bdc3c7;
            }
        """)
        self.test_btn.clicked.connect(self.test_connection)
        layout.addWidget(self.test_btn)
        
        # Progress bar
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setStyleSheet("QProgressBar { border: 1px solid #bdc3c7; border-radius: 3px; }")
        layout.addWidget(self.progress)
        
        # Status label
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("padding: 5px; border-radius: 3px;")
        layout.addWidget(self.status_label)
        
        # Buttons
        button_layout = QHBoxLayout()
        self.ok_btn = QPushButton("Save & Continue")
        self.ok_btn.setStyleSheet("""
            QPushButton {
                background-color: #27ae60;
                color: white;
                padding: 8px 16px;
                border: none;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #229954;
            }
        """)
        self.ok_btn.clicked.connect(self.save_and_continue)
        
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c;
                color: white;
                padding: 8px 16px;
                border: none;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #c0392b;
            }
        """)
        self.cancel_btn.clicked.connect(self.reject)
        
        button_layout.addWidget(self.ok_btn)
        button_layout.addWidget(self.cancel_btn)
        layout.addLayout(button_layout)
        
    def load_current_settings(self):
        """Load current database settings from settings.json"""
        try:
            db_settings = get_database_settings()
            
            self.server_combo.setCurrentText(db_settings.get('server', ''))
            self.db_name.setText(db_settings.get('name', 'MESDB3'))
            self.username.setText(db_settings.get('username', 'sa'))
            self.password.setText(db_settings.get('password', ''))
        except Exception as e:
            print(f"Error loading current settings: {e}")
    
    def populate_server_list(self):
        """Populate the server combo box with detected SQL Server instances"""
        instances = self.detect_sql_server_instances()
        
        for instance in instances:
            self.server_combo.addItem(instance)
    
    def detect_sql_server_instances(self):
        """Detect available SQL Server instances on the local machine"""
        instances = []
        
        try:
            # Method 1: Try to enumerate SQL Server instances using PowerShell
            cmd = ['powershell', '-Command', 
                   "Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\Microsoft SQL Server' -Name InstalledInstances | Select-Object -ExpandProperty InstalledInstances"]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if result.returncode == 0 and result.stdout.strip():
                instances = [line.strip() for line in result.stdout.strip().split('\n') if line.strip()]
        except Exception:
            pass
        
        # Add common default instances
        default_instances = [
            'localhost',
            'localhost\\SQLEXPRESS',
            'localhost\\MSSQLSERVER',
            '(local)',
            '(local)\\SQLEXPRESS',
            '(local)\\MSSQLSERVER',
            socket.gethostname(),
            f"{socket.gethostname()}\\SQLEXPRESS",
            f"{socket.gethostname()}\\MSSQLSERVER"
        ]
        
        # Add detected instances to the list
        for instance in instances:
            if instance not in default_instances:
                default_instances.append(instance)
        
        return default_instances
    
    def test_connection(self):
        """Test the database connection with current settings"""
        self.test_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.status_label.setText("Testing connection...")
        self.status_label.setStyleSheet("padding: 5px; border-radius: 3px; background-color: #f39c12; color: white;")
        
        # Use QTimer to avoid freezing the GUI
        QTimer.singleShot(100, self._do_test_connection)
    
    def _do_test_connection(self):
        server = self.server_combo.currentText()
        database = self.db_name.text()
        username = self.username.text()
        password = self.password.text()
        
        try:
            # Test connection to master database first
            master_conn_str = (
                f'DRIVER={{ODBC Driver 17 for SQL Server}};'
                f'SERVER={server};DATABASE=master;UID={username};PWD={password}'
            )
            
            conn = pyodbc.connect(master_conn_str, timeout=5)
            conn.close()
            
            # Test connection to target database
            target_conn_str = (
                f'DRIVER={{ODBC Driver 17 for SQL Server}};'
                f'SERVER={server};DATABASE={database};UID={username};PWD={password}'
            )
            
            try:
                conn = pyodbc.connect(target_conn_str, timeout=5)
                conn.close()
                self.status_label.setText("✓ Connection successful! Database is ready.")
                self.status_label.setStyleSheet("padding: 5px; border-radius: 3px; background-color: #27ae60; color: white;")
            except pyodbc.Error as e:
                if 'Cannot open database' in str(e):
                    # Database doesn't exist, offer to create it
                    reply = QMessageBox.question(
                        self, "Database Not Found", 
                        f"Database '{database}' does not exist. Would you like to create it?",
                        QMessageBox.Yes | QMessageBox.No
                    )
                    
                    if reply == QMessageBox.Yes:
                        try:
                            conn = pyodbc.connect(master_conn_str, autocommit=True)
                            cursor = conn.cursor()
                            cursor.execute(f"CREATE DATABASE [{database}]")
                            cursor.close()
                            conn.close()
                            self.status_label.setText("✓ Database created and connection successful!")
                            self.status_label.setStyleSheet("padding: 5px; border-radius: 3px; background-color: #27ae60; color: white;")
                        except Exception as create_error:
                            self.status_label.setText(f"✗ Error creating database: {create_error}")
                            self.status_label.setStyleSheet("padding: 5px; border-radius: 3px; background-color: #e74c3c; color: white;")
                    else:
                        self.status_label.setText("✗ Database does not exist")
                        self.status_label.setStyleSheet("padding: 5px; border-radius: 3px; background-color: #e74c3c; color: white;")
                else:
                    self.status_label.setText(f"✗ Connection failed: {e}")
                    self.status_label.setStyleSheet("padding: 5px; border-radius: 3px; background-color: #e74c3c; color: white;")
                    
        except Exception as e:
            self.status_label.setText(f"✗ Connection failed: {e}")
            self.status_label.setStyleSheet("padding: 5px; border-radius: 3px; background-color: #e74c3c; color: white;")
        
        finally:
            self.test_btn.setEnabled(True)
            self.progress.setVisible(False)
    
    def get_database_settings(self):
        """Return the current database settings as a dictionary"""
        return {
            'server': self.server_combo.currentText(),
            'name': self.db_name.text(),
            'username': self.username.text(),
            'password': self.password.text()
        }
    
    def save_settings(self):
        """Save the current settings to settings.json"""
        try:
            new_settings = self.get_database_settings()
            if update_database_settings(new_settings):
                return True
            else:
                QMessageBox.warning(self, "Error", "Could not save settings to settings.json")
                return False
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not save settings: {e}")
            return False
    
    def save_and_continue(self):
        """Save settings and accept the dialog"""
        if self.save_settings():
            self.accept()
        else:
            QMessageBox.critical(self, "Error", "Failed to save settings. Please try again.")
