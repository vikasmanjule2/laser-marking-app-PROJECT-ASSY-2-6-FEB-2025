import sys
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QTabWidget, QVBoxLayout, 
    QWidget, QStatusBar, QDialog, QLineEdit, 
    QLabel, QDialogButtonBox, QMessageBox,QHBoxLayout
)
from PyQt5.QtCore import Qt
import pyodbc
import os
import importlib.util

# First, let's add the login dialog class at the top of main_app.py
class LoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Login")
        self.setFixedSize(300, 150)
        
        self.setup_ui()
        
    def setup_ui(self):
        layout = QVBoxLayout(self)
        
        # Username
        self.username_edit = QLineEdit()
        self.username_edit.setPlaceholderText("Username")
        
        # Password
        self.password_edit = QLineEdit()
        self.password_edit.setPlaceholderText("Password")
        self.password_edit.setEchoMode(QLineEdit.Password)
        
        # Buttons
        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        
        # Add widgets to layout
        layout.addWidget(QLabel("Username:"))
        layout.addWidget(self.username_edit)
        layout.addWidget(QLabel("Password:"))
        layout.addWidget(self.password_edit)
        layout.addWidget(button_box)
    
    def get_credentials(self):
        return {
            'username': self.username_edit.text().strip(),
            'password': self.password_edit.text()
        }

# Then update the MainApplication class
class MainApplication(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MES Application")
        self.setGeometry(100, 100, 1000, 700)
        
        # User data
        self.current_user = None
        self.user_role = None
        
        # Show login dialog
        if not self.show_login():
            sys.exit(0)  # Exit if login failed or cancelled
            
        self.init_ui()
    
    def show_login(self):
        """Show login dialog and authenticate user"""
        while True:
            dialog = LoginDialog(self)
            if dialog.exec_() != QDialog.Accepted:
                return False
                
            credentials = dialog.get_credentials()
            
            # Authenticate user and get user info
            user_info = self.authenticate(credentials['username'], credentials['password'])
            if user_info:
                self.current_user = user_info['username']
                self.user_role = user_info['role']
                return True
            else:
                QMessageBox.warning(self, "Login Failed", "Invalid username or password")
    
    def _hash_password(self, password):
        """Hash the password using SHA-256"""
        import hashlib
        return hashlib.sha256(password.encode('utf-8')).hexdigest()
    
    def authenticate(self, username, password):
        """
        Authenticate user against the database
        Returns user info dict if successful, False otherwise
        """
        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            
            # Get user data from database
            cursor.execute("""
                SELECT username, password, role, finger_id 
                FROM users 
                WHERE username = ?
            """, (username,))
            
            result = cursor.fetchone()
            if not result:
                print(f"User {username} not found")
                return False
                
            stored_password = result[1]
            hashed_password = self._hash_password(password)
            
            if hashed_password == stored_password:
                return {
                    'username': result[0],
                    'role': result[2],
                    'finger_id': result[3]
                }
                
            print("Password does not match")
            return False
            
        except Exception as e:
            print(f"Authentication error: {str(e)}")
            return False
    
    def get_user_role(self, username):
        """Get user role (replace with your actual role retrieval logic)"""
        try:
            conn = self.get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT role FROM users WHERE username = ?", (username,))
            result = cursor.fetchone()
            return result[0] if result else 'user'  # Default to 'user' if not found
        except Exception as e:
            print(f"Error getting user role: {str(e)}")
            return 'user'
    
    def init_ui(self):
        """Initialize the user interface"""
        # Create main widget and layout
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        layout = QVBoxLayout(main_widget)
        
        # Create a horizontal layout for the user info bar
        user_info_layout = QHBoxLayout()
        
        # Add user info label
        self.user_info_label = QLabel()
        self.update_user_info_display()
        user_info_layout.addWidget(self.user_info_label)
        
        # Add stretch to push user info to the right
        user_info_layout.addStretch()
        
        # Add user info layout to main layout
        layout.addLayout(user_info_layout)
        
        # Create tab widget
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        
        # Add status bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        
        # Add tabs based on user role
        self.setup_tabs()
        
        # Show welcome message
        self.status_bar.showMessage(f"Welcome, {self.current_user} ({self.user_role})", 5000)
    
    def update_user_info_display(self):
        """Update the user information display"""
        if hasattr(self, 'user_info_label') and self.current_user:
            role_display = self.user_role.capitalize()
            self.user_info_label.setText(f"User: {self.current_user} | Role: {role_display}")
            self.user_info_label.setStyleSheet("""
                QLabel {
                    font-weight: bold;
                    color: #2c3e50;
                    padding: 5px;
                    background-color: #ecf0f1;
                    border-radius: 3px;
                }
            """)
    
    def setup_tabs(self):
        """Setup tabs based on user role"""
        # Clear existing tabs
        while self.tabs.count() > 0:
            self.tabs.removeTab(0)
        
        # Tab 1: Label Design (only for admin/operator roles)
        if self.user_role in ['admin', 'operator']:
            try:
                # Import the new label design tab
                from label_design_tab_qt_new import LabelDesignTabUIQt
                self.label_tab = LabelDesignTabUIQt(self)
                # Pass user info to the label design tab
                self.label_tab.set_user_info(self.current_user, self.user_role)
                self.tabs.addTab(self.label_tab, "Label Design")
            except ImportError:
                # Fallback to old implementation if new one fails to import
                try:
                    from label_design_tab_qt import LabelDesignTabUIQt as OldLabelDesignTab
                    self.label_tab = OldLabelDesignTab(self)
                    if hasattr(self.label_tab, 'set_user_info'):
                        self.label_tab.set_user_info(self.current_user, self.user_role)
                    self.tabs.addTab(self.label_tab, "Label Design")
                except Exception as e:
                    error_msg = f"Error loading Label Design tab: {str(e)}"
                    print(error_msg)
                    self.status_bar.showMessage(error_msg, 5000)
            except Exception as e:
                error_msg = f"Error initializing Label Design tab: {str(e)}"
                print(error_msg)
                self.status_bar.showMessage(error_msg, 5000)
        else:
            self.status_bar.showMessage("Insufficient privileges to access Label Design tab", 3000)
        
        # Tab 2: Data Monitor (for all users)
        try:
            from table_monitor_apph import TableMonitorApp
            self.monitor_tab = TableMonitorApp()
            # Pass user info to the monitor tab if needed
            if hasattr(self.monitor_tab, 'set_user_info'):
                self.monitor_tab.set_user_info(self.current_user, self.user_role)
            self.tabs.addTab(self.monitor_tab, "Data Monitor")
        except Exception as e:
            error_msg = f"Error loading Data Monitor tab: {str(e)}"
            print(error_msg)
            self.status_bar.showMessage(error_msg, 5000)
        
        # Tab 3: Event Log (for all users)
        try:
            from event_log_tab_qt import EventLogTabUIQt
            self.event_tab = EventLogTabUIQt(self)
            # Pass user info to the event log tab if needed
            if hasattr(self.event_tab, 'set_user_info'):
                self.event_tab.set_user_info(self.current_user, self.user_role)
            self.tabs.addTab(self.event_tab, "Alarm Log")
        except Exception as e:
            error_msg = f"Error loading Event Log tab: {str(e)}"
            print(error_msg)
            self.status_bar.showMessage(error_msg, 5000)
            
        # Update the user info display after tabs are set up
        self.update_user_info_display()
    
    def get_db_connection(self):
        """Get database connection using settings from settings.json"""
        try:
            import json
            import os
            
            # Path to settings.json in the same directory as main_app.py
            settings_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'settings.json')
            
            # Read database settings
            with open(settings_path, 'r') as f:
                settings = json.load(f)
            
            # Get database settings
            db_settings = settings.get('database', {})
            
            # Build connection string
            conn_str = (
                f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                f"SERVER={db_settings.get('server', 'DESKTOP-T253B5U')};"
                f"DATABASE={db_settings.get('name', 'MESDB3')};"
                f"UID={db_settings.get('username', '')};"
                f"PWD={db_settings.get('password', '')}"
            )
            
            # Create and return connection
            return pyodbc.connect(conn_str)
            
        except FileNotFoundError:
            raise Exception(f"Settings file not found at: {settings_path}")
        except json.JSONDecodeError:
            raise Exception("Error parsing settings.json. Please check the file format.")
        except pyodbc.Error as e:
            raise Exception(f"Database connection error: {str(e)}")
        except Exception as e:
            raise Exception(f"Unexpected error while connecting to database: {str(e)}")

def setup_single_instance(app_name):
    """Check if another instance is running and show warning if needed."""
    import ctypes
    from PyQt5.QtWidgets import QMessageBox, QApplication
    import sys
    
    # Create a unique mutex name
    mutex_name = f"Global\\{app_name}_Mutex"
    
    # Try to create a mutex
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, mutex_name)
    last_error = ctypes.windll.kernel32.GetLastError()
    
    # If the mutex already exists, another instance is running
    if last_error == 183:  # ERROR_ALREADY_EXISTS
        # Try to find and bring the existing window to front
        hwnd = ctypes.windll.user32.FindWindowW(None, "MES Application")
        if hwnd:
            # Restore if minimized
            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE = 9
            # Bring to front
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        
        # Show message
        app = QApplication.instance() or QApplication(sys.argv)
        msg = QMessageBox()
        msg.setIcon(QMessageBox.Warning)
        msg.setWindowTitle("Application Already Running")
        msg.setText(f"{app_name} is already running.")
        msg.setInformativeText("The application is already running. Switching to the existing instance.")
        msg.setStandardButtons(QMessageBox.Ok)
        msg.exec_()
        return False
    
    # Clean up the mutex when the application exits
    import atexit
    atexit.register(ctypes.windll.kernel32.ReleaseMutex, mutex)
    atexit.register(ctypes.windll.kernel32.CloseHandle, mutex)
    
    return True
def main():
    app = QApplication(sys.argv)
    
    # Set application style
    app.setStyle('Fusion')
    
    # Create and show the main window
    window = MainApplication()
    window.show()
    
    sys.exit(app.exec_())

if __name__ == "__main__":
    import sys
    import os
    
    # Set the application name for instance checking
    app_name = "DataMonitor"
    
    # Check for existing instance
    if not setup_single_instance(app_name):
        sys.exit(1)
        
    # Hide console window when running as .exe
    if getattr(sys, 'frozen', False):
        import ctypes
        ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)
    
    main()