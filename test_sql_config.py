#!/usr/bin/env python3
"""
Test script for SQL configuration dialog
This script simulates a database connection failure and shows the SQL config dialog
"""

import sys
import os
from PyQt5.QtWidgets import QApplication, QMessageBox
from PyQt5.QtCore import Qt

# Add current directory to path so we can import our modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sql_config_dialog import SQLConfigDialog
from database_utils import test_database_connection, get_database_settings

def test_sql_config():
    """Test the SQL configuration dialog"""
    app = QApplication(sys.argv)
    
    print("Testing SQL configuration dialog...")
    print("Current database settings:", get_database_settings())
    
    # Test current connection
    success, error = test_database_connection()
    if success:
        print("✓ Database connection successful!")
    else:
        print(f"✗ Database connection failed: {error}")
        
        # Show SQL config dialog
        reply = QMessageBox.question(
            None, "Database Connection Failed", 
            f"Could not connect to the database.\nError: {error}\n\nWould you like to configure SQL Server settings?",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            dialog = SQLConfigDialog()
            if dialog.exec_() == SQLConfigDialog.Accepted:
                print("✓ SQL configuration saved successfully!")
                print("New database settings:", get_database_settings())
                
                # Test connection again
                success, error = test_database_connection()
                if success:
                    print("✓ Database connection successful after configuration!")
                else:
                    print(f"✗ Database connection still failed: {error}")
            else:
                print("✗ SQL configuration cancelled")
        else:
            print("✗ SQL configuration declined")
    
    return 0

if __name__ == "__main__":
    sys.exit(test_sql_config())
