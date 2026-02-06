import sys
import pyodbc
from PyQt5.QtWidgets import (
    QApplication, QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QLineEdit, QPushButton, QProgressBar, QFormLayout, QMessageBox,
    QTableWidget, QTableWidgetItem, QInputDialog, QComboBox
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QPixmap, QFont, QIcon, QColor
from PyQt5.QtWidgets import QGraphicsDropShadowEffect
import json
import hashlib
import os
import random
from sql_config_dialog import SQLConfigDialog
from database_utils import get_database_settings

class LoginDialogQt(QDialog):
    def __init__(self, db_settings, parent=None):
        super().__init__(parent)
        self.db_settings = db_settings
        self.user_info = None

        self.setWindowTitle("Login")
        self.setMinimumSize(520, 420)
        self._apply_window_icon()
        self.init_ui()
        self.apply_styles()

    def showEvent(self, event):
        super().showEvent(event)
        try:
            self.showFullScreen()
        except Exception:
            self.showMaximized()

    def _apply_window_icon(self):
        try:
            candidates = [
                'hyundaiSymbol.png', 'HyundaiSymbol.png', 'HyundaiSymbol.jpg',
                'hyundaiSymbol.png', 'adisoft_logo.png', 'adisoft_logo.jpg'
            ]
            for name in candidates:
                if os.path.exists(name):
                    self.setWindowIcon(QIcon(name))
                    break
        except Exception:
            pass

    def init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 12, 24, 24)
        root.setSpacing(16)

        header = QHBoxLayout()
        header.setSpacing(8)
        header.addStretch()
        # Keep header minimal (no logos at top)
        root.addLayout(header)

        # Center column with Hyundai logo and title above the glass card (moved slightly up)
        center_col = QVBoxLayout()
        center_col.setSpacing(12)
        center_col.setAlignment(Qt.AlignHCenter)

        self.hyundai_logo = QLabel()
        self.hyundai_logo.setObjectName("HyundaiLogo")
        self._load_logo_into_label(self.hyundai_logo, [
            'HyundaiSymbol.png', 'hyundaiSymbol.png', 'HyundaiSymbol.jpg',
            'hyundai_logo.png', 'hyundai.png', 'hyundai.jpg'
        ], height=110)
        center_col.addWidget(self.hyundai_logo, 0, Qt.AlignHCenter)

        self.title_label = QLabel("Login")
        self.title_label.setObjectName("TitleLabel")
        self.title_label.setAlignment(Qt.AlignCenter)
        center_col.addWidget(self.title_label)

        self.card = QWidget()
        self.card.setObjectName("Card")
        self.card.setMinimumWidth(520)
        card = QVBoxLayout(self.card)
        card.setContentsMargins(24, 24, 24, 24)
        card.setSpacing(14)

        # Drop shadow for glass effect
        try:
            shadow = QGraphicsDropShadowEffect(self.card)
            shadow.setBlurRadius(40)
            shadow.setOffset(0, 10)
            shadow.setColor(QColor(0, 0, 0, 160))
            self.card.setGraphicsEffect(shadow)
        except Exception:
            pass

        form_layout = QFormLayout()
        form_layout.setLabelAlignment(Qt.AlignRight)
        self.username_entry = QLineEdit()
        self.username_entry.setPlaceholderText("Enter your username")
        self.password_entry = QLineEdit()
        self.password_entry.setEchoMode(QLineEdit.Password)
        self.password_entry.setPlaceholderText("Enter your password")
        username_label = QLabel("Username:")
        username_label.setStyleSheet("color: black;")
        password_label = QLabel("Password:")
        password_label.setStyleSheet("color: black;")
        form_layout.addRow(username_label, self.username_entry)
        form_layout.addRow(password_label, self.password_entry)
        card.addLayout(form_layout)

        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setObjectName("StatusLabel")
        card.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        self.progress_bar.setObjectName("ProgressBar")
        card.addWidget(self.progress_bar)

        button_layout = QHBoxLayout()
        self.login_btn = QPushButton("Login")
        self.fingerprint_btn = QPushButton("Fingerprint Login")
        self.register_btn = QPushButton("Register User")
        self.cancel_btn = QPushButton("Cancel")
        button_layout.addWidget(self.register_btn)
        button_layout.addStretch()
        button_layout.addWidget(self.fingerprint_btn)
        button_layout.addWidget(self.login_btn)
        button_layout.addWidget(self.cancel_btn)
        card.addLayout(button_layout)

        # Put card centered
        card_row = QHBoxLayout()
        card_row.addStretch()
        card_row.addWidget(self.card)
        card_row.addStretch()
        center_col.addLayout(card_row)

        # Vertically center the center column (logo + card)
        root.addStretch()
        root.addLayout(center_col)
        root.addStretch()

        # Footer with Adisoft branding at bottom-right (fixed at bottom)
        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addStretch()
        self.adisoft_text = QLabel("Software Developer")
        self.adisoft_text.setObjectName("AdisoftText")
        footer.addWidget(self.adisoft_text, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.adisoft_logo = QLabel()
        self.adisoft_logo.setObjectName("AdisoftLogo")
        self._load_logo_into_label(self.adisoft_logo, [
            'adisoft_logo.png', 'adisoft.png', 'adisoft.jpg', 's.png'
        ], height=60)
        footer.addWidget(self.adisoft_logo, 0, Qt.AlignRight | Qt.AlignVCenter)
        root.addLayout(footer)

        self.login_btn.clicked.connect(self.try_login)
        self.fingerprint_btn.clicked.connect(self.try_fingerprint_login)
        self.register_btn.clicked.connect(self.show_registration_dialog)
        self.cancel_btn.clicked.connect(self.reject)
        self.username_entry.returnPressed.connect(self.try_login)
        self.password_entry.returnPressed.connect(self.try_login)

        self.username_entry.setFocus()

    def _load_logo_into_label(self, label: QLabel, candidates, height=72):
        try:
            pix = None
            for name in candidates:
                if os.path.exists(name):
                    pix = QPixmap(name)
                    break
            if pix is None:
                label.setText("")
                label.setFixedSize(1, 1)
                return
            scaled = pix.scaledToHeight(height, Qt.SmoothTransformation)
            label.setPixmap(scaled)
            label.setMinimumSize(scaled.size())
        except Exception:
            label.setText("")

    def apply_styles(self):
        self.setStyleSheet(
            """
            /* Light theme background */
            QDialog {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #f8fafc, stop:1 #eef2f7);
            }
            QLabel#TitleLabel { color: #0f172a; font-size: 22px; font-weight: 600; }
            QLabel#AdisoftText { color: #334155; font-size: 11px; padding-right: 6px; }
            QLabel#SubtitleLabel { color: #475569; font-size: 12px; }
            QLabel#StatusLabel { color: #dc2626; font-size: 12px; }
            QWidget#Card {
                background-color: rgba(255, 255, 255, 0.85);
                border: 1px solid rgba(0, 0, 0, 0.08);
                border-radius: 16px;
            }
            QLineEdit {
                background: #ffffff;
                color: #0f172a;
                border: 1px solid #cbd5e1;
                border-radius: 10px;
                padding: 8px 10px;
                selection-background-color: #bfdbfe;
            }
            QLineEdit:focus { border-color: #2563eb; }
            QComboBox { color: #0f172a; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 4px 6px; }
            QFormLayout > QLabel { color: #0f172a; }
            QProgressBar {
                background: #e5e7eb; border: 1px solid #cbd5e1; border-radius: 6px; height: 10px;
            }
            QProgressBar::chunk { background-color: #3b82f6; }
            QPushButton {
                background-color: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; border-radius: 10px; padding: 8px 14px;
            }
            QPushButton:hover { background-color: #f1f5f9; }
            QPushButton:pressed { background-color: #e2e8f0; }
            QPushButton#Primary { background-color: #2563eb; border-color: #1d4ed8; color: #ffffff; }
            QPushButton#Warn { background-color: #f59e0b; border-color: #d97706; color: #111827; }
            QPushButton#Success { background-color: #10b981; border-color: #059669; color: #111827; }
            """
        )

    def try_login(self):
        self.login_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.status_label.setText("")

        # Use QTimer to avoid freezing the GUI during DB operation
        QTimer.singleShot(100, self._do_login)

    def _do_login(self):
        username = self.username_entry.text().strip()
        password = self.password_entry.text().strip()

        if not username or not password:
            self.status_label.setText("Username and password are required.")
            self._reset_ui()
            return

        # Hash the entered password to compare with stored encrypted password
        hashed_password = hashlib.sha256(password.encode()).hexdigest()

        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={self.db_settings['server']};"
            f"DATABASE={self.db_settings['name']};"
            f"UID={self.db_settings['username']};"
            f"PWD={self.db_settings['password']}"
        )
        try:
            with pyodbc.connect(conn_str) as conn:
                with conn.cursor() as c:
                    c.execute('SELECT user_id, username, role, finger_id FROM users WHERE username=? AND password=?', (username, hashed_password))
                    user = c.fetchone()
            
            if user:
                self.user_info = {'user_id': user[0], 'username': user[1], 'role': user[2], 'finger_id': user[3]}
                self.accept() # Close the dialog and return QDialog.Accepted
            else:
                self.status_label.setText("Invalid credentials.")
        except pyodbc.Error as e:
            self.status_label.setText("DB connection error.")
            # Show SQL configuration dialog
            reply = QMessageBox.question(
                self, "Database Connection Failed", 
                f"Could not connect to the database.\nError: {e}\n\nWould you like to configure SQL Server settings?",
                QMessageBox.Yes | QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                # Show SQL configuration dialog
                sql_dialog = SQLConfigDialog(self)
                if sql_dialog.exec_() == QDialog.Accepted:
                    # Reload settings and retry login
                    try:
                        self.db_settings = get_database_settings()
                        # Retry the login with new settings
                        self._do_login()
                        return
                    except Exception as retry_error:
                        self.status_label.setText("Failed to reload settings after configuration.")
                        QMessageBox.critical(self, "Error", f"Failed to reload settings: {retry_error}")
                else:
                    self.status_label.setText("SQL configuration cancelled.")
            else:
                self.status_label.setText("Database connection failed.")
        except Exception as e:
            self.status_label.setText("An unexpected error occurred.")
            QMessageBox.critical(self, "Error", f"An unexpected error occurred.\nError: {e}")
        finally:
            self._reset_ui()

    def _reset_ui(self):
        self.progress_bar.setVisible(False)
        self.login_btn.setEnabled(True)
        self.cancel_btn.setEnabled(True)
        self.fingerprint_btn.setEnabled(True)

    def get_user_info(self):
        return self.user_info

    def try_fingerprint_login(self):
        """Login using fingerprint from SAVIOR DB TEMPDATA table"""
        self.status_label.setText("Waiting for fingerprint scan...")
        self.progress_bar.setVisible(True)
        self.fingerprint_btn.setEnabled(False)
        
        QTimer.singleShot(100, self._do_fingerprint_login)

    def _do_fingerprint_login(self):
        """Check SAVIOR DB TEMPDATA for recent fingerprint and authenticate"""
        try:
            # Connect to SAVIOR database to get paycode list
            savior_settings = self.db_settings.get('savior_database', {})
            savior_conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={savior_settings.get('server', 'DESKTOP-T253B5U')};DATABASE={savior_settings.get('name', 'SAVIOR')};UID={savior_settings.get('username', 'sa')};PWD={savior_settings.get('password', 'sql_123')}"
                
            with pyodbc.connect(savior_conn_str) as savior_conn:
                with savior_conn.cursor() as c:
                    # Get latest CARD_NO from TEMPDATA
                    c.execute("SELECT TOP 1 CARD_NO FROM TEMPDATA ORDER BY ID DESC")
                    row = c.fetchone()
                    
                    if not row or not row[0]:
                        self.status_label.setText("No fingerprint detected. Please scan finger.")
                        self._reset_ui()
                        return
                    
                    card_no = str(row[0]).strip()
                    
                    # Extract paycode parts (concatenated data)
                    if len(card_no) >= 4:
                        paycode1 = card_no[:2]  # First 2 chars
                        paycode2 = card_no[2:4]  # Next 2 chars
                    else:
                        paycode1 = card_no
                        paycode2 = ""
            
            # Check against MESDB3 users table
            MESDB3_conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={self.db_settings['server']};"
                f"DATABASE={self.db_settings['name']};"
                f"UID={self.db_settings['username']};"
                f"PWD={self.db_settings['password']}"
            )
            
            with pyodbc.connect(MESDB3_conn_str) as MESDB3_conn:
                with MESDB3_conn.cursor() as c:
                    # Check if any user has matching finger_id (paycode1 or paycode2)
                    c.execute("""
                        SELECT user_id, username, role, finger_id 
                        FROM users 
                        WHERE finger_id = ? OR finger_id = ?
                    """, (paycode1, paycode2))
                    
                    user = c.fetchone()
                
                    if user:
                        self.user_info = {
                            'user_id': user[0], 
                            'username': user[1], 
                            'role': user[2], 
                            'finger_id': user[3]
                        }
                        self.status_label.setText(f"Fingerprint login successful: {user[1]}")
                        QTimer.singleShot(1000, self.accept)
                    else:
                        self.status_label.setText("Fingerprint not registered. Please register first.")
                        self._reset_ui()
                        
        except Exception as e:
            # Show informative dialog about SAVIOR database unavailability
            print(f"[WARNING] Fingerprint login failed - SAVIOR database issue: {e}")
            
            # Show user-friendly message
            QMessageBox.warning(
                self, 
                "SAVIOR Database Unavailable", 
                "SAVIOR database is not available for fingerprint authentication.\n\n"
                "Possible reasons:\n"
                "• SAVIOR database server is not running\n"
                "• Database connection settings are incorrect\n"
                "• TEMPDATA table does not exist\n\n"
                "Please use username/password login or contact administrator to configure SAVIOR database."
            )
            
            self.status_label.setText("Fingerprint login unavailable - use username/password")
            self._reset_ui()

    def show_registration_dialog(self):
        """Show user registration dialog (admin/engineer only)"""
        # First check if current user is admin/engineer
        if not self._check_admin_access():
            return
            
        dialog = UserRegistrationDialog(self.db_settings, self)
        if dialog.exec_() == QDialog.Accepted:
            self.status_label.setText("User registered successfully!")

    def _check_admin_access(self):
        """Check if current session has admin/engineer access"""
        # Simple admin login for registration access
        username, ok = QInputDialog.getText(self, 'Admin Access Required', 'Enter admin username:')
        if not ok or not username:
            return False
            
        password, ok = QInputDialog.getText(self, 'Admin Access Required', 'Enter admin password:', QLineEdit.Password)
        if not ok or not password:
            return False
            
        try:
            conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={self.db_settings['server']};"
                f"DATABASE={self.db_settings['name']};"
                f"UID={self.db_settings['username']};"
                f"PWD={self.db_settings['password']}"
            )
            
            with pyodbc.connect(conn_str) as conn:
                with conn.cursor() as c:
                    # Hash the entered password to compare with stored encrypted password
                    hashed_password = hashlib.sha256(password.encode()).hexdigest()
                    c.execute('SELECT role FROM users WHERE username=? AND password=?', (username, hashed_password))
                    user = c.fetchone()
                    
                    if user and user[0] in ['admin', 'engineer']:
                        return True
                    else:
                        QMessageBox.warning(self, 'Access Denied', 'Only Admin/Engineer can register users.')
                        return False
                        
        except Exception as e:
            QMessageBox.critical(self, 'Error', f'Authentication failed: {e}')
            return False

class UserRegistrationDialog(QDialog):
    def __init__(self, db_settings, parent=None):
        super().__init__(parent)
        self.db_settings = db_settings
        self.setWindowTitle("User Registration")
        self.setFixedSize(400, 300)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        
        form_layout = QFormLayout()
        
        self.username_entry = QLineEdit()
        self.username_entry.setPlaceholderText("Enter username")
        
        self.password_entry = QLineEdit()
        self.password_entry.setEchoMode(QLineEdit.Password)
        self.password_entry.setPlaceholderText("Enter password")
        
        self.role_combo = QComboBox()
        self.role_combo.addItems(["operator", "engineer", "admin"])
        
        self.paycode_combo = QComboBox()
        self.paycode_combo.setEditable(True)
        self.load_paycodes()
        
        form_layout.addRow(QLabel("Username:"), self.username_entry)
        form_layout.addRow(QLabel("Password:"), self.password_entry)
        form_layout.addRow(QLabel("Role:"), self.role_combo)
        form_layout.addRow(QLabel("Paycode (Fingerprint ID):"), self.paycode_combo)
        
        layout.addLayout(form_layout)
        
        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("color: red;")
        layout.addWidget(self.status_label)
        
        button_layout = QHBoxLayout()
        self.register_btn = QPushButton("Register")
        self.cancel_btn = QPushButton("Cancel")
        
        button_layout.addStretch()
        button_layout.addWidget(self.register_btn)
        button_layout.addWidget(self.cancel_btn)
        layout.addLayout(button_layout)
        
        self.register_btn.clicked.connect(self.register_user)
        self.cancel_btn.clicked.connect(self.reject)

    def load_paycodes(self):
        """Load paycodes from SAVIOR DB MASTER_DATA table"""
        try:
            savior_settings = self.db_settings.get('savior_database', {})
            savior_conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={savior_settings.get('server', 'DESKTOP-T253B5U')};DATABASE={savior_settings.get('name', 'SAVIOR')};UID={savior_settings.get('username', 'sa')};PWD={savior_settings.get('password', 'sql_123')}"
            
            with pyodbc.connect(savior_conn_str) as conn:
                with conn.cursor() as c:
                    c.execute("SELECT DISTINCT PAYCODE FROM MASTER_DATA ORDER BY PAYCODE")
                    rows = c.fetchall()
                    
                    for row in rows:
                        if row[0]:
                            self.paycode_combo.addItem(str(row[0]))
                            
        except Exception as e:
            # Show informative dialog about SAVIOR database unavailability
            print(f"[WARNING] Failed to load paycodes from SAVIOR database: {e}")
            
            # Show user-friendly message
            QMessageBox.information(
                self, 
                "SAVIOR Database Unavailable", 
                "SAVIOR database is not available for loading fingerprint paycodes.\n\n"
                "You can still register users by:\n"
                "• Using default paycode options (01-10)\n"
                "• Entering custom fingerprint IDs manually\n\n"
                "Note: SAVIOR database integration will be available when the database is configured."
            )
            
            # Add some default paycode options
            default_paycodes = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10"]
            for paycode in default_paycodes:
                self.paycode_combo.addItem(paycode)
            # Make the combo box editable so users can enter custom values
            self.paycode_combo.setEditable(True)

    def register_user(self):
        """Register new user in MESDB3 users table"""
        username = self.username_entry.text().strip()
        password = self.password_entry.text().strip()
        role = self.role_combo.currentText()
        finger_id = self.paycode_combo.currentText().strip()
        
        if not username or not password or not finger_id:
            self.status_label.setText("All fields are required.")
            return
            
        try:
            conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={self.db_settings['server']};"
                f"DATABASE={self.db_settings['name']};"
                f"UID={self.db_settings['username']};"
                f"PWD={self.db_settings['password']}"
            )
            
            with pyodbc.connect(conn_str) as conn:
                with conn.cursor() as c:
                    # Check if username already exists
                    c.execute("SELECT COUNT(*) FROM users WHERE username = ?", (username,))
                    if c.fetchone()[0] > 0:
                        self.status_label.setText("Username already exists.")
                        return
                    # Check if finger_id already exists
                    c.execute("SELECT COUNT(*) FROM users WHERE finger_id = ?", (finger_id,))
                    if c.fetchone()[0] > 0:
                        self.status_label.setText("Fingerprint ID already registered.")
                        return
                    
                    # Insert new user with hashed password
                    hashed_password = hashlib.sha256(password.encode()).hexdigest()
                    c.execute("""
                        INSERT INTO users (username, password, role, finger_id) 
                        VALUES (?, ?, ?, ?)
                    """, (username, hashed_password, role, finger_id))
                    
                    conn.commit()
                    self.accept()
                    
        except pyodbc.Error as e:
            # Handle unique constraint violation codes (SQL Server: 2627, 2601)
            err = str(e)
            if '2627' in err or '2601' in err:
                self.status_label.setText("Duplicate detected. Username or Fingerprint already exists.")
            else:
                self.status_label.setText(f"Registration failed: {e}")
        except Exception as e:
            self.status_label.setText(f"Registration failed: {e}")

class UserManagementDialog(QDialog):
    def __init__(self, db_settings=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("User Management")
        self.resize(600, 400)
        self.db_settings = db_settings
        self.users = self._load_users_from_db() if db_settings else {}
        self.init_ui()
        self.load_users()

    def _load_users_from_db(self):
        """Load users from SQL database instead of JSON file"""
        users = {}
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT username, role, finger_id FROM users")
                for row in cursor.fetchall():
                    users[row[0]] = {
                        'role': row[1],
                        'finger_id': row[2] if row[2] else ''
                    }
        except Exception as e:
            print(f"[ERROR] Failed to load users from database: {e}")
        return users

    def _save_users_to_db(self):
        """Save users to SQL database instead of JSON file"""
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                # Update or insert users
                for username, info in self.users.items():
                    cursor.execute("""
                        IF EXISTS (SELECT 1 FROM users WHERE username = ?)
                            UPDATE users SET role = ?, last_login = ? WHERE username = ?
                        ELSE
                            INSERT INTO users (username, role, last_login) VALUES (?, ?, ?)
                    """, (username, info['role'], info.get('last_login'), username, username, info['role'], info.get('last_login')))
                conn.commit()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save users to database: {e}")

    def init_ui(self):
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Username", "Role", "Fingerprint ID"])
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(QLabel("Manage users below. Select a row to edit or delete."))
        layout.addWidget(self.table)
        btn_layout = QHBoxLayout()
        self.add_btn = QPushButton("Add User")
        self.add_btn.clicked.connect(self.add_user)
        btn_layout.addWidget(self.add_btn)
        self.edit_btn = QPushButton("Edit Selected")
        self.edit_btn.clicked.connect(self.edit_selected)
        btn_layout.addWidget(self.edit_btn)
        self.delete_btn = QPushButton("Delete Selected")
        self.delete_btn.clicked.connect(self.delete_selected)
        btn_layout.addWidget(self.delete_btn)
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self.accept)
        btn_layout.addWidget(self.save_btn)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.cancel_btn)
        layout.addLayout(btn_layout)

    def load_users(self):
        self.table.setRowCount(0)
        for username, info in self.users.items():
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(username))
            self.table.setItem(row, 1, QTableWidgetItem(info.get('role', 'user')))
            self.table.setItem(row, 2, QTableWidgetItem(str(info.get('finger_id', ''))))

    def add_user(self):
        username, ok = QInputDialog.getText(self, "Add User", "Username:")
        if not ok or not username:
            return
        if username in self.users:
            QMessageBox.warning(self, "Exists", "User already exists.")
            return
        password, ok = QInputDialog.getText(self, "Add User", "Password:", QLineEdit.Password)
        if not ok or not password:
            return
        role, ok = QInputDialog.getItem(self, "Add User", "Role:", ["admin", "engineer", "operator"], 1, False)
        if not ok:
            return
        # Prompt for required fingerprint ID (avoid NULL unique constraint issues)
        while True:
            finger_id, ok = QInputDialog.getText(self, "Add User", "Fingerprint ID (required):")
            if not ok:
                return
            finger_id = (finger_id or '').strip()
            if finger_id:
                break
            QMessageBox.warning(self, "Missing Fingerprint ID", "Please enter a Fingerprint ID.")
        # Check uniqueness in DB before saving
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT COUNT(*) FROM users WHERE finger_id = ?", (finger_id,))
                if cursor.fetchone()[0] > 0:
                    QMessageBox.warning(self, "Exists", "Fingerprint ID already registered. Use a different one.")
                    return
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to validate fingerprint uniqueness: {e}")
            return
        self.users[username] = {
            'password': self._hash_password(password),
            'role': role,
            'finger_id': finger_id
        }
        self._save_user_to_db(username, password, role, finger_id)
        self.load_users()

    def edit_selected(self):
        selected = self.table.selectedItems()
        if not selected:
            QMessageBox.warning(self, "No Selection", "Select a user to edit.")
            return
        row = selected[0].row()
        username = self.table.item(row, 0).text()
        info = self.users.get(username, {})
        new_password, ok = QInputDialog.getText(self, "Edit User", f"New Password for {username} (leave blank to keep current):", QLineEdit.Password)
        if ok and new_password:
            info['password'] = self._hash_password(new_password)
        new_role, ok = QInputDialog.getItem(self, "Edit User", f"Role for {username}:", ["admin", "engineer", "operator"], 0 if info.get('role') == 'admin' else (1 if info.get('role') == 'engineer' else 2), False)
        if ok:
            info['role'] = new_role
        self.users[username] = info
        if 'password' in info:
            self._update_user_in_db(username, info)
        else:
            self._update_user_role_in_db(username, info['role'])
        self.load_users()

    def delete_selected(self):
        selected = self.table.selectedItems()
        if not selected:
            QMessageBox.warning(self, "No Selection", "Select a user to delete.")
            return
        row = selected[0].row()
        username = self.table.item(row, 0).text()
        if QMessageBox.question(self, "Delete User", f"Delete user '{username}'?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            self._delete_user_from_db(username)
            self.users.pop(username, None)
            self.load_users()

    def _save_user_to_db(self, username, password, role, finger_id):
        """Save new user to SQL database"""
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO users (username, password, role, finger_id) VALUES (?, ?, ?, ?)", 
                               (username, self._hash_password(password), role, finger_id.strip()))
                conn.commit()
        except pyodbc.Error as e:
            err = str(e)
            if '2627' in err or '2601' in err:
                QMessageBox.critical(self, "Error", "Duplicate detected. Username or Fingerprint already exists.")
            else:
                QMessageBox.critical(self, "Error", f"Failed to save user to database: {e}")

    def _update_user_in_db(self, username, info):
        """Update user in SQL database"""
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("UPDATE users SET password = ?, role = ? WHERE username = ?", 
                             (info['password'], info['role'], username))
                conn.commit()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to update user in database: {e}")

    def _update_user_role_in_db(self, username, role):
        """Update user role in SQL database"""
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("UPDATE users SET role = ? WHERE username = ?", (role, username))
                conn.commit()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to update user role in database: {e}")

    def _delete_user_from_db(self, username):
        """Delete user from SQL database"""
        try:
            import pyodbc
            conn_str = f"DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={self.db_settings['server']};DATABASE={self.db_settings['name']};UID={self.db_settings['username']};PWD={self.db_settings['password']}"
            with pyodbc.connect(conn_str) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM users WHERE username = ?", (username,))
                conn.commit()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to delete user from database: {e}")

    def _hash_password(self, password):
        return hashlib.sha256(password.encode()).hexdigest()

class FingerprintLoginDialogQt(QDialog):
    def __init__(self, db_settings, parent=None):
        super().__init__(parent)
        self.db_settings = db_settings
        self.user_info = None
        self.setWindowTitle("Login Required")
        self.setFixedSize(340, 260)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Scan your finger to login"))
        scan_btn = QPushButton("Scan Finger")
        scan_btn.clicked.connect(self.scan_finger)
        layout.addWidget(scan_btn)
        self.status = QLabel("Waiting for scan or admin login...")
        layout.addWidget(self.status)
        layout.addWidget(QLabel("Or login as admin:"))
        form = QFormLayout()
        self.admin_user_entry = QLineEdit()
        self.admin_pw_entry = QLineEdit()
        self.admin_pw_entry.setEchoMode(QLineEdit.Password)
        form.addRow("Admin Username:", self.admin_user_entry)
        form.addRow("Admin Password:", self.admin_pw_entry)
        layout.addLayout(form)
        admin_btn = QPushButton("Admin Login")
        admin_btn.clicked.connect(self.admin_login)
        layout.addWidget(admin_btn)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        layout.addWidget(self.cancel_btn)

    def scan_finger(self):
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
            c.execute("SELECT user_id, username, role FROM users WHERE finger_id=?", (self.finger_id,))
            row = c.fetchone()
            conn.close()
            if row:
                self.user_info = {'user_id': row[0], 'username': row[1], 'role': row[2], 'finger_id': self.finger_id}
                self.accept()
            else:
                self.status.setText("Finger not recognized. Try again or use admin login.")
        except Exception as e:
            self.status.setText(f"DB error: {e}")

    def admin_login(self):
        username = self.admin_user_entry.text().strip()
        password = self.admin_pw_entry.text().strip()
        if not username or not password:
            self.status.setText("Enter admin username and password.")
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
            # Hash the entered password to compare with stored encrypted password
            hashed_password = hashlib.sha256(password.encode()).hexdigest()
            c.execute("SELECT user_id, username, role, finger_id FROM users WHERE username=? AND password=? AND role='admin'", (username, hashed_password))
            row = c.fetchone()
            conn.close()
            if row:
                self.user_info = {'user_id': row[0], 'username': row[1], 'role': row[2], 'finger_id': row[3]}
                self.accept()
            else:
                self.status.setText("Admin login failed. Check credentials.")
        except Exception as e:
            self.status.setText(f"DB error: {e}")

    def get_user_info(self):
        return self.user_info

class FingerprintRegistrationDialogQt(QDialog):
    def __init__(self, db_settings, parent=None):
        super().__init__(parent)
        self.db_settings = db_settings
        self.setWindowTitle("Register Fingerprint")
        self.setFixedSize(340, 220)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Register a new fingerprint for a user"))
        form = QFormLayout()
        self.username_entry = QLineEdit()
        form.addRow("Username:", self.username_entry)
        self.finger_id_entry = QLineEdit()
        form.addRow("Finger ID:", self.finger_id_entry)
        layout.addLayout(form)
        scan_btn = QPushButton("Scan Finger (Simulate)")
        scan_btn.clicked.connect(self.scan_finger)
        layout.addWidget(scan_btn)
        self.status = QLabel("")
        layout.addWidget(self.status)
        save_btn = QPushButton("Register")
        save_btn.clicked.connect(self.register_fingerprint)
        layout.addWidget(save_btn)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        layout.addWidget(cancel_btn)

    def scan_finger(self):
        import random
        finger_id = f"FINGER_{random.randint(10000,99999)}"
        self.finger_id_entry.setText(finger_id)
        self.status.setText(f"Scanned Finger ID: {finger_id}")

    def register_fingerprint(self):
        username = self.username_entry.text().strip()
        finger_id = self.finger_id_entry.text().strip()
        if not username or not finger_id:
            self.status.setText("Username and Finger ID required.")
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
            c.execute("UPDATE users SET finger_id=? WHERE username=?", (finger_id, username))
            conn.commit()
            conn.close()
            self.status.setText(f"Fingerprint registered for {username}.")
            QTimer.singleShot(1000, self.accept)
        except Exception as e:
            self.status.setText(f"DB error: {e}")

# Example usage:
if __name__ == '__main__':
    # This is for testing the dialog independently
    # In the main app, you'll import and use LoginDialogQt directly
    app = QApplication(sys.argv)
    
    # IMPORTANT: Replace with your actual DB settings for testing
    test_db_settings = {
        'server': 'your_server_name',
        'name': 'your_database_name',
        'username': 'your_db_username',
        'password': 'your_db_password'
    }

    dialog = LoginDialogQt(test_db_settings)
    if dialog.exec_() == QDialog.Accepted:
        user = dialog.get_user_info()
        print("Login successful!")
        print(f"User Info: {user}")
    else:
        print("Login cancelled.")
    
    sys.exit()
