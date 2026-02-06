import sys
import os
import time
import psutil
from PyQt5.QtWidgets import QApplication, QMessageBox

def check_single_instance(app_name):
    """Check if another instance of the application is already running."""
    current_pid = os.getpid()
    
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            # Skip the current process
            if proc.info['pid'] == current_pid:
                continue
                
            # Check if this is our application
            if (proc.info['name'] == 'python.exe' or 
                proc.info['name'] == f'{app_name}.exe' or
                (proc.info['cmdline'] and any(app_name in cmd for cmd in proc.info['cmdline']))):
                
                # Check if it's the same script
                cmd_line = ' '.join(proc.info['cmdline'] or [])
                if app_name in cmd_line or f'{app_name}.exe' in cmd_line:
                    return False, proc.info['pid']
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    
    return True, None

def show_warning_dialog(app_name, existing_pid):
    """Show a warning dialog if another instance is running."""
    app = QApplication.instance()
    if not app:
        app = QApplication(sys.argv)
    
    msg = QMessageBox()
    msg.setIcon(QMessageBox.Warning)
    msg.setWindowTitle("Application Already Running")
    msg.setText(f"{app_name} is already running (PID: {existing_pid}).")
    msg.setInformativeText("Please close the existing instance before starting a new one.")
    msg.setStandardButtons(QMessageBox.Ok)
    msg.exec_()

def ensure_single_instance(app_name):
    """Ensure only one instance of the application is running."""
    is_single, pid = check_single_instance(app_name)
    if not is_single:
        show_warning_dialog(app_name, pid)
        return False
    return True

if __name__ == "__main__":
    if len(sys.argv) > 1:
        app_name = sys.argv[1]
        if ensure_single_instance(app_name):
            print(f"No other instance of {app_name} is running.")
        else:
            print(f"Another instance of {app_name} is already running.")
    else:
        print("Please provide the application name as an argument.")
