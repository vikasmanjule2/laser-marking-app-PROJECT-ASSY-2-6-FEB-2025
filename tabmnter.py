import sys
import os
import json
import pyodbc
from PyQt5.QtWidgets import (QApplication, QMainWindow, QTableWidget, QTableWidgetItem, 
                            QVBoxLayout, QHBoxLayout, QWidget, QPushButton, QLabel, 
                            QLineEdit, QHeaderView, QAction, QToolBar, QMessageBox,
                            QTabWidget, QComboBox, QFrame, QGridLayout, QDateTimeEdit,
                            QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
                            QCheckBox, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
                            QPushButton, QComboBox, QDateEdit, QTimeEdit, QSpinBox,
                            QDoubleSpinBox, QTextEdit, QListWidget, QListWidgetItem,
                            QAbstractItemView, QSplitter, QMenu, QMenuBar, QStatusBar,
                            QProgressBar, QFileDialog, QInputDialog, QRadioButton,
                            QButtonGroup, QTabWidget, QTabBar, QStyleFactory, QStyle,
                            QSizePolicy, QSpacerItem, QFrame, QScrollArea, QSplitter,
                            QCalendarWidget)
from PyQt5.QtCore import Qt, QTimer, QDateTime, QDate, QTime, QSize, QEvent, QObject, QPoint, pyqtSignal, QRect, QSettings
from PyQt5.QtGui import QIcon, QColor, QFont, QPixmap, QPainter, QPen, QBrush, QLinearGradient, QPalette, QTextCursor, QTextCharFormat, QTextFormat, QSyntaxHighlighter, QTextDocument, QTextDocumentFragment
import re

# Database configuration
SETTINGS_FILE = 'settings.json'

def get_sqlserver_conn_str():
    """Get SQL Server connection string from settings.json"""
    try:
        with open(SETTINGS_FILE, 'r') as f:
            settings = json.load(f)
        db = settings['database']
        return (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={db['server']};DATABASE={db['name']};UID={db['username']};PWD={db['password']}"
        )
    except Exception as e:
        print(f"Error loading database settings: {e}")
        return ""

def format_timestamp(value):
    """
    Format timestamp by removing last 3 digits of milliseconds if present.
    Handles various timestamp formats including SQL Server datetime formats.
    """
    if value is None or value == "":
        return value
    
    value_str = str(value)
    
    # Pattern to match timestamps with milliseconds (7 digits after decimal)
    # Examples: 
    # - "2023-11-16 12:34:56.1234567"
    # - "2023-11-16 12:34:56.123"
    # - "2023-11-16T12:34:56.1234567"
    pattern = r'(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}\.\d{3})\d{4}'
    
    # Check if the value matches the pattern with 7-digit milliseconds
    match = re.match(pattern, value_str)
    if match:
        # Remove the last 4 digits (keeping only 3 digits for milliseconds)
        return match.group(1)
    
    # Pattern for 6-digit milliseconds
    pattern_6 = r'(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}\.\d{2})\d{3}'
    match_6 = re.match(pattern_6, value_str)
    if match_6:
        return match_6.group(1)
    
    # Pattern for 5-digit milliseconds  
    pattern_5 = r'(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}\.\d{1})\d{2}'
    match_5 = re.match(pattern_5, value_str)
    if match_5:
        return match_5.group(1)
    
    # If no pattern matches, return the original value
    return value_str

class FilterDialog(QDialog):
    def __init__(self, parent=None, columns=None, table_name=None):
        super().__init__(parent)
        self.columns = columns or []
        self.table_name = table_name
        self.filters = {}
        self.setWindowTitle(f"Filter Data - {table_name}" if table_name else "Filter Data")
        self.setMinimumWidth(600)
        self.init_ui()
    
    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # Search box for all columns
        search_layout = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search in all columns...")
        search_layout.addWidget(QLabel("Search:"))
        search_layout.addWidget(self.search_edit)
        
        # Add button to add new filter
        self.add_filter_btn = QPushButton("Add Filter")
        self.add_filter_btn.clicked.connect(self.add_filter_row)
        
        # Scroll area for filters
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_content = QWidget()
        self.filters_layout = QVBoxLayout(self.scroll_content)
        self.scroll_area.setWidget(self.scroll_content)
        
        # Buttons
        button_box = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel | 
            QDialogButtonBox.Apply | QDialogButtonBox.Reset
        )
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        button_box.button(QDialogButtonBox.Apply).clicked.connect(self.on_apply_filters)
        button_box.button(QDialogButtonBox.Reset).clicked.connect(self.reset_filters)
        
        # Add widgets to main layout
        layout.addLayout(search_layout)
        layout.addWidget(self.add_filter_btn)
        layout.addWidget(self.scroll_area, 1)  # Make scroll area expandable
        layout.addWidget(button_box)
        
        # Add initial filter row
        self.add_filter_row()
    
    def add_filter_row(self, column="", operator="contains", value=""):
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        
        # Column selector
        column_combo = QComboBox()
        column_combo.addItem("", "")  # Empty option
        for col in self.columns:
            column_combo.addItem(col, col)
        if column:
            idx = column_combo.findData(column)
            if idx >= 0:
                column_combo.setCurrentIndex(idx)
        
        # Operator selector
        operator_combo = QComboBox()
        
        # Value container
        value_container = QWidget()
        value_container.setLayout(QHBoxLayout())
        value_container.layout().setContentsMargins(0, 0, 0, 0)
        
        # Default value widget (can be replaced by date/time picker)
        value_edit = QLineEdit(value)
        value_container.layout().addWidget(value_edit)
        
        # Function to update operators and value widget based on column type
        def update_operators_and_widget(col_name):
            # Clear existing widgets
            while value_container.layout().count():
                item = value_container.layout().takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            
            # Default operators for text
            operators = [
                ("contains", "contains"),
                ("not contains", "not contains"),
                ("equals", "="),
                ("not equals", "!="),
                (">", ">"),
                (">=", ">="),
                ("<", "<"),
                ("<=", "<="),
                ("starts with", "starts with"),
                ("ends with", "ends with"),
                ("is empty", "is empty"),
                ("is not empty", "is not empty")
            ]
            
            # Check if column is a timestamp/datetime column
            is_timestamp = col_name and any(keyword in col_name.lower() for keyword in 
                                      ["date", "time", "at", "timestamp", "processed", "received"])
            
            if is_timestamp:
                # Update operators for timestamp
                operators = [
                    ("equals", "="),
                    ("not equals", "!="),
                    ("after", ">"),
                    ("before", "<"),
                    ("on or after", ">="),
                    ("on or before", "<="),
                    ("between", "between"),
                    ("is empty", "is empty"),
                    ("is not empty", "is not empty")
                ]
                
                # Create date time edit
                date_edit = QDateTimeEdit()
                date_edit.setCalendarPopup(True)
                date_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
                
                # Try to parse existing value
                try:
                    if value:
                        dt = QDateTime.fromString(value, "yyyy-MM-dd HH:mm:ss")
                        if dt.isValid():
                            date_edit.setDateTime(dt)
                except:
                    pass
                
                value_container.layout().addWidget(date_edit)
                value_edit = date_edit
            else:
                # For non-timestamp columns, use regular text input
                value_edit = QLineEdit(value)
                value_container.layout().addWidget(value_edit)
            
            # Update operator combo
            operator_combo.clear()
            for text, data in operators:
                operator_combo.addItem(text, data)
            
            # Set default operator
            if operator and operator in [op[1] for op in operators]:
                idx = operator_combo.findData(operator)
                if idx >= 0:
                    operator_combo.setCurrentIndex(idx)
            elif operators:
                operator_combo.setCurrentIndex(0)
            
            # Store reference to the current value widget
            row.value_widget = value_edit
        
        # Initial setup
        update_operators_and_widget(column)
        
        # Connect column change signal
        column_combo.currentTextChanged.connect(update_operators_and_widget)
        
        # Handle "between" operator for timestamps
        def on_operator_changed(op):
            if not hasattr(row, 'value_widget'):
                return
                
            if op == "between" and isinstance(row.value_widget, QDateTimeEdit):
                # Create a container for the range
                range_container = QWidget()
                range_layout = QHBoxLayout(range_container)
                range_layout.setContentsMargins(0, 0, 0, 0)
                
                # First date
                date1 = QDateTimeEdit()
                date1.setCalendarPopup(True)
                date1.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
                
                # "and" label
                and_label = QLabel("and")
                
                # Second date
                date2 = QDateTimeEdit()
                date2.setCalendarPopup(True)
                date2.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
                date2.setDateTime(date1.dateTime().addDays(1))  # Default to next day
                
                # Add to layout
                range_layout.addWidget(date1)
                range_layout.addWidget(and_label)
                range_layout.addWidget(date2)
                
                # Replace the current widget
                current_widget = value_container.layout().takeAt(0).widget()
                if current_widget:
                    current_widget.deleteLater()
                value_container.layout().addWidget(range_container)
                
                # Store references
                row.value_widget = range_container
                row.date1 = date1
                row.date2 = date2
            elif hasattr(row, 'date1'):  # Revert to single date picker
                current_widget = value_container.layout().takeAt(0).widget()
                if current_widget:
                    current_widget.deleteLater()
                    
                date_edit = QDateTimeEdit()
                date_edit.setCalendarPopup(True)
                date_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
                if hasattr(row, 'date1'):
                    date_edit.setDateTime(row.date1.dateTime())
                    delattr(row, 'date1')
                    delattr(row, 'date2')
                value_container.layout().addWidget(date_edit)
                row.value_widget = date_edit
        
        operator_combo.currentTextChanged.connect(on_operator_changed)
        
        # Remove button
        remove_btn = QPushButton("✕")
        remove_btn.setMaximumWidth(30)
        remove_btn.clicked.connect(lambda: self.remove_filter_row(row))
        
        # Add widgets to row
        row_layout.addWidget(column_combo, 2)
        row_layout.addWidget(operator_combo, 1)
        row_layout.addWidget(value_container, 2)
        row_layout.addWidget(remove_btn)
        
        # Add row to layout
        self.filters_layout.addWidget(row)
        
        # Store references
        row.column_combo = column_combo
        row.operator_combo = operator_combo
        row.value_container = value_container
        
        return row
    
    def remove_filter_row(self, row):
        # Only remove if there's more than one row
        if self.filters_layout.count() > 1:
            self.filters_layout.removeWidget(row)
            row.deleteLater()
    
    def get_filters(self):
        filters = []
        for i in range(self.filters_layout.count()):
            row = self.filters_layout.itemAt(i).widget()
            if not row or not hasattr(row, 'column_combo'):
                continue
                
            column = row.column_combo.currentText()
            operator = row.operator_combo.currentData()
            
            # Get value based on widget type
            if not hasattr(row, 'value_container') or row.value_container.layout().count() == 0:
                continue
                
            value_widget = row.value_container.layout().itemAt(0).widget()
            
            if isinstance(value_widget, QDateTimeEdit):
                value = value_widget.dateTime().toString("yyyy-MM-dd HH:mm:ss")
            elif hasattr(row, 'date1'):  # For between operator
                date1 = row.date1.dateTime().toString("yyyy-MM-dd HH:mm:ss")
                date2 = row.date2.dateTime().toString("yyyy-MM-dd HH:mm:ss")
                value = f"{date1} to {date2}"
            else:
                value = value_widget.text()
            
            if column and (value or operator in ['is empty', 'is not empty']):
                filters.append({
                    'column': column,
                    'operator': operator,
                    'value': value
                })
        
        return {
            'search_text': self.search_edit.text(),
            'filters': filters
        }

    def on_apply_filters(self):
        """Apply filters and keep the dialog open"""
        try:
            if self.parent():
                filters = self.get_filters()
                # Pass both filters and table_name to parent
                self.parent().apply_filters(filters, self.table_name)
        except Exception as e:
            print(f"Error applying filters: {str(e)}")

    def apply_filters(self):
        """Apply filters and close the dialog"""
        try:
            if self.parent():
                filters = self.get_filters()
                # Pass both filters and table_name to parent
                self.parent().apply_filters(filters, self.table_name)
                self.accept()  # Close the dialog after applying
        except Exception as e:
            print(f"Error applying filters: {str(e)}")

    def reset_filters(self):
        try:
            # Clear all filter rows except the first one
            while self.filters_layout.count() > 1:  # Keep at least one row
                row = self.filters_layout.itemAt(1).widget()  # Always remove the second row
                if row:
                    self.filters_layout.removeWidget(row)
                    row.deleteLater()
            
            # Reset the first row if it exists
            if self.filters_layout.count() > 0:
                first_row = self.filters_layout.itemAt(0).widget()
                if first_row:
                    if hasattr(first_row, 'column_combo'):
                        first_row.column_combo.setCurrentIndex(0)
                    if hasattr(first_row, 'operator_combo'):
                        first_row.operator_combo.setCurrentIndex(0)
                    
                    # Clear the value widget
                    if hasattr(first_row, 'value_container') and hasattr(first_row.value_container, 'layout'):
                        layout = first_row.value_container.layout()
                        if layout and layout.count() > 0:
                            value_widget = layout.itemAt(0).widget()
                            if value_widget:
                                if isinstance(value_widget, QDateTimeEdit):
                                    value_widget.setDateTime(QDateTime.currentDateTime())
                                elif isinstance(value_widget, QLineEdit):
                                    value_widget.clear()
            
            # Clear search
            if hasattr(self, 'search_edit'):
                self.search_edit.clear()
            
            # Reset filters
            self.filters = {}
            
            # Only try to apply filters if we have a valid parent
            if hasattr(self, 'parent') and self.parent() and hasattr(self.parent(), 'apply_filters'):
                try:
                    self.parent().apply_filters({}, self.table_name)
                except Exception as e:
                    print(f"Error applying filters after reset: {str(e)}")
                    
        except Exception as e:
            print(f"Error in reset_filters: {str(e)}")


class TableMonitorApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MES Data Monitor")
        self.setGeometry(100, 100, 1400, 900)
        
        # Initialize database connection
        self.conn = self._get_db_connection()
        
        # Store filter states for each table
        self.table_filters = {
            "MES Data": {"search_text": "", "filters": []},
            "VIN Processed": {"search_text": "", "filters": []},
            "Reprint": {"search_text": "", "filters": []},
            "Final Processed": {"search_text": "", "filters": []}
        }
        
        # Track current table for filtering
        self.current_table_name = None
        
        # NEW: Today filter state
        self.today_filter_enabled = False
        
        # Setup UI
        self._init_ui()
        
        # Setup auto-refresh timer
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.refresh_all_tables)
        self.refresh_interval = 5000  # 5 seconds
        self.refresh_timer.start(self.refresh_interval)
        
        # Initial data load
        self.refresh_all_tables()
    
    def _get_db_connection(self):
        """Create and return a database connection using settings from settings.json"""
        try:
            conn_str = get_sqlserver_conn_str()
            if not conn_str:
                raise Exception("Could not load database connection settings")
            return pyodbc.connect(conn_str, autocommit=True)
        except Exception as e:
            QMessageBox.critical(self, "Database Error", f"Failed to connect to database: {str(e)}")
            return None
    
    def _init_ui(self):
        """Initialize the main UI components"""
        try:
            # Main widget and layout
            main_widget = QWidget()
            self.setCentralWidget(main_widget)
            main_layout = QVBoxLayout(main_widget)
            
            # Create toolbar
            self._create_toolbar()
            
            # Create status bar
            self.statusBar().showMessage("Ready")
            
            # Create a grid layout for the tables
            grid_layout = QGridLayout()
            
            # Create table widgets directly (not in tabs)
            self.mes_table = self._create_table_widget("MES Data")
            self.vin_processed_table = self._create_table_widget("VIN Processed")
            self.reprint_table = self._create_table_widget("Reprint")
            self.final_processed_table = self._create_table_widget("Final Processed")
            
            # Add tables to grid layout (2x2)
            grid_layout.addWidget(self._create_table_group("MES Data", self.mes_table), 0, 0)
            grid_layout.addWidget(self._create_table_group("VIN Processed", self.vin_processed_table), 0, 1)
            grid_layout.addWidget(self._create_table_group("Reprint", self.reprint_table), 1, 0)
            grid_layout.addWidget(self._create_table_group("Final Processed", self.final_processed_table), 1, 1)
            
            # Set stretch factors
            grid_layout.setRowStretch(0, 1)
            grid_layout.setRowStretch(1, 1)
            grid_layout.setColumnStretch(0, 1)
            grid_layout.setColumnStretch(1, 1)
            
            # Add action buttons
            button_layout = QHBoxLayout()
            
            self.refresh_btn = QPushButton("Refresh All")
            self.refresh_btn.clicked.connect(self.refresh_all_tables)
            
            self.reprint_btn = QPushButton("Reprint Selected")
            self.reprint_btn.clicked.connect(self.move_to_reprint)
            
            button_layout.addWidget(self.refresh_btn)
            button_layout.addWidget(self.reprint_btn)
            button_layout.addStretch()
            
            # Add widgets to main layout
            main_layout.addLayout(grid_layout)
            main_layout.addLayout(button_layout)
            
            # Create a dictionary to map table names to widgets
            self.table_widgets = {
                "MES Data": self.mes_table,
                "VIN Processed": self.vin_processed_table,
                "Reprint": self.reprint_table,
                "Final Processed": self.final_processed_table
            }
            
            # Set layout
            main_widget.setLayout(main_layout)
            
        except Exception as e:
            QMessageBox.critical(self, "UI Initialization Error", f"Failed to initialize UI: {str(e)}")
            raise
    
    def _create_toolbar(self):
        """Create the main toolbar"""
        toolbar = self.addToolBar("Tools")
        
        # Refresh action
        refresh_action = QAction("Refresh All", self)
        refresh_action.setShortcut("F5")
        refresh_action.triggered.connect(self.refresh_all_tables)
        toolbar.addAction(refresh_action)
        
        # Auto-refresh toggle
        self.auto_refresh_action = QAction("Auto-refresh (5s)", self, checkable=True)
        self.auto_refresh_action.setChecked(True)
        self.auto_refresh_action.triggered.connect(self.toggle_auto_refresh)
        toolbar.addAction(self.auto_refresh_action)
        
        # Add separator
        toolbar.addSeparator()
        
        # TODAY'S DATA FILTER BUTTON - NEW FEATURE
        self.today_filter_action = QAction("Show Today's Data", self, checkable=True)
        self.today_filter_action.setChecked(False)
        self.today_filter_action.triggered.connect(self.toggle_today_filter)
        toolbar.addAction(self.today_filter_action)
        
        # Add separator
        toolbar.addSeparator()
        
        # Edit action
        edit_action = QAction("Edit Selected", self)
        edit_action.triggered.connect(lambda: self.edit_selected_row())
        toolbar.addAction(edit_action)
        
        # Delete action
        delete_action = QAction("Delete Selected", self)
        delete_action.triggered.connect(lambda: self.delete_selected_row())
        toolbar.addAction(delete_action)
        
        # Add separator
        toolbar.addSeparator()
        
        # Filter action
        filter_action = QAction("Filter", self)
        filter_action.triggered.connect(self.show_filter_dialog)
        toolbar.addAction(filter_action)
    
    def toggle_today_filter(self, enabled):
        """Toggle today's data filter on/off"""
        self.today_filter_enabled = enabled
        if enabled:
            self.statusBar().showMessage("Showing today's data only")
            # Apply today filter to all tables
            self.apply_today_filter()
        else:
            self.statusBar().showMessage("Showing all data")
            # Refresh without today filter
            self.refresh_all_tables()

    def apply_today_filter(self):
        """Apply today's date filter to SQL queries"""
        if not hasattr(self, 'today_filter_enabled') or not self.today_filter_enabled:
            return
        
        # Apply today filter to each table
        for table_name in self.table_widgets.keys():
            self.refresh_table_with_today_filter(table_name)

    def refresh_table_with_today_filter(self, table_name):
        """Refresh table with today's date filter applied to SQL query"""
        try:
            table = self.table_widgets[table_name]
            
            # Save selection
            selected_rows_data = []
            if table.selectedItems():
                selected_rows = set()
                for item in table.selectedItems():
                    selected_rows.add(item.row())
                for row in selected_rows:
                    row_data = {}
                    for col in range(table.columnCount()):
                        header = table.horizontalHeaderItem(col).text()
                        item = table.item(row, col)
                        row_data[header] = item.text() if item else ""
                    selected_rows_data.append(row_data)
            
            # Clear table
            table.setRowCount(0)
            
            # Build query with today's date filter
            cursor = self.conn.cursor()
            base_query = ""
            
            if table_name == "MES Data":
                base_query = f"""
                SELECT TOP 100 * FROM mes_data 
                WHERE (
                    CAST(received_at AS DATE) = CAST(GETDATE() AS DATE)
                    OR CAST(processed_at AS DATE) = CAST(GETDATE() AS DATE)
                    OR CAST(timestamp AS DATE) = CAST(GETDATE() AS DATE)
                    OR CAST(created_date AS DATE) = CAST(GETDATE() AS DATE)
                )
                ORDER BY id DESC
                """
            elif table_name == "VIN Processed":
                base_query = f"""
                SELECT TOP 100 * FROM VIN_PROCESSED 
                WHERE (
                    CAST(processed_at AS DATE) = CAST(GETDATE() AS DATE)
                    OR CAST(timestamp AS DATE) = CAST(GETDATE() AS DATE)
                    OR CAST(created_date AS DATE) = CAST(GETDATE() AS DATE)
                )
                ORDER BY id DESC
                """
            elif table_name == "Reprint":
                base_query = f"""
                SELECT TOP 100 * FROM reprint 
                WHERE CAST(created_date AS DATE) = CAST(GETDATE() AS DATE)
                ORDER BY id DESC
                """
            elif table_name == "Final Processed":
                base_query = f"""
                SELECT TOP 100 * FROM FINAL_PROCESSED 
                WHERE (
                    CAST(processed_at AS DATE) = CAST(GETDATE() AS DATE)
                    OR CAST(timestamp AS DATE) = CAST(GETDATE() AS DATE)
                )
                ORDER BY id DESC
                """
            
            try:
                cursor.execute(base_query)
                rows = cursor.fetchall()
            except Exception as query_error:
                # If date filtering fails, fall back to regular query
                print(f"Today filter query failed: {str(query_error)}")
                self.refresh_table(table_name)
                return
            
            # Populate table
            if rows:
                # Get column names
                if table.columnCount() == 0:
                    columns = [column[0] for column in cursor.description]
                    table.setColumnCount(len(columns))
                    table.setHorizontalHeaderLabels(columns)
                
                for row_num, row_data in enumerate(rows):
                    table.insertRow(row_num)
                    for col_num, data in enumerate(row_data):
                        header = table.horizontalHeaderItem(col_num).text() if col_num < table.columnCount() else ""
                        display_value = str(data) if data is not None else ""
                        
                        if header and any(keyword in header.lower() for keyword in 
                                       ['received', 'processed', 'timestamp', 'time', 'date', 'at']):
                            display_value = format_timestamp(display_value)
                        
                        item = QTableWidgetItem(display_value)
                        table.setItem(row_num, col_num, item)
            
            # Restore selection
            if selected_rows_data:
                restored_count = 0
                for row in range(table.rowCount()):
                    current_row_data = {}
                    for col in range(table.columnCount()):
                        header = table.horizontalHeaderItem(col).text()
                        item = table.item(row, col)
                        current_row_data[header] = item.text() if item else ""
                    
                    for selected_row_data in selected_rows_data:
                        if self._row_data_matches(current_row_data, selected_row_data):
                            for col in range(table.columnCount()):
                                item = table.item(row, col)
                                if item:
                                    item.setSelected(True)
                            restored_count += 1
                            break
                
                if restored_count > 0:
                    self.statusBar().showMessage(f"{table_name} today's data loaded. {restored_count} selection(s) restored.")
            
            # Apply UI filters
            if table_name in self.table_filters:
                self.apply_filters(None, table_name)
                
        except Exception as e:
            self.statusBar().showMessage(f"Error refreshing {table_name} with today filter: {str(e)}")
    
    def _create_table_widget(self, title):
        """Create a table widget with common settings"""
        try:
            # Create table
            table = QTableWidget()
            table.setObjectName(f"{title.replace(' ', '_')}_table")
            table.setSelectionBehavior(QTableWidget.SelectRows)
            table.setSelectionMode(QTableWidget.MultiSelection)  # Enable multi-selection
            table.setEditTriggers(QTableWidget.NoEditTriggers)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            table.verticalHeader().setVisible(False)
            table.setAlternatingRowColors(True)
            table.setSortingEnabled(True)
            table.setContextMenuPolicy(Qt.CustomContextMenu)
            table.customContextMenuRequested.connect(lambda pos, t=title: self._show_context_menu(pos, t))
            
            # Store reference to the table's title
            table.title = title
            
            return table
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to create {title} table: {str(e)}")
            raise
            
    def _create_table_group(self, title, table_widget):
        """Create a group box containing a table and its controls"""
        group = QGroupBox(title)
        layout = QVBoxLayout(group)
        
        # Add table to layout
        layout.addWidget(table_widget)
        
        # Add action buttons
        button_layout = QHBoxLayout()
        
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(lambda: self.refresh_table(title))
        
        filter_btn = QPushButton("Filter")
        filter_btn.clicked.connect(lambda checked, name=title: self.show_filter_dialog(name))
        
        edit_btn = QPushButton("Edit")
        edit_btn.clicked.connect(lambda: self.edit_selected_row(title))
        
        delete_btn = QPushButton("Delete")
        delete_btn.clicked.connect(lambda: self.delete_selected_row(title))
        
        # Only show reprint button for source tables (not the reprint table itself)
        if title != "Reprint":
            reprint_btn = QPushButton("Move to Reprint")
            reprint_btn.clicked.connect(lambda: self.move_selected_to_reprint(title))
        else:
            reprint_btn = QPushButton("Clear Reprint")
            reprint_btn.clicked.connect(lambda: self.clear_reprint_table())
        
        button_layout.addWidget(refresh_btn)
        button_layout.addWidget(filter_btn)
        button_layout.addWidget(edit_btn)
        button_layout.addWidget(delete_btn)
        button_layout.addWidget(reprint_btn)
        button_layout.addStretch()
        
        layout.addLayout(button_layout)
        
        return group
        
    def _show_context_menu(self, position, table_name):
        """Show context menu for table actions"""
        menu = QMenu()
        
        refresh_action = menu.addAction("Refresh")
        filter_action = menu.addAction("Filter")
        menu.addSeparator()
        edit_action = menu.addAction("Edit")
        delete_action = menu.addAction("Delete")
        
        # Only show move to reprint option for source tables
        reprint_action = None
        if table_name != "Reprint":
            reprint_action = menu.addAction("Move to Reprint")
        
        action = menu.exec_(self.table_widgets[table_name].viewport().mapToGlobal(position))
        
        if action == refresh_action:
            self.refresh_table(table_name)
        elif action == filter_action:
            self.show_filter_dialog(table_name)
        elif action == edit_action:
            self.edit_selected_row(table_name)
        elif action == delete_action:
            self.delete_selected_row(table_name)
        elif action == reprint_action and table_name != "Reprint":
            self.move_selected_to_reprint(table_name)
    
    def refresh_all_tables(self):
        """Refresh all tables and latest records with error handling"""
        try:
            # Check if connection is still valid
            if not self.conn or self.conn.closed:
                self.conn = self._get_db_connection()
                if not self.conn:
                    self.statusBar().showMessage("Database connection lost. Please check connection.")
                    return
            
            # Use QApplication.processEvents to prevent hanging
            QApplication.processEvents()
            
            # Check if today filter is enabled
            if hasattr(self, 'today_filter_enabled') and self.today_filter_enabled:
                self.apply_today_filter()
                return
            
            self.refresh_table("MES Data")
            QApplication.processEvents()
            
            self.refresh_table("VIN Processed") 
            QApplication.processEvents()
            
            self.refresh_table("Reprint")
            QApplication.processEvents()
            
            self.refresh_table("Final Processed")
            QApplication.processEvents()
            
            self.statusBar().showMessage(f"Last updated: {QDateTime.currentDateTime().toString('yyyy-MM-dd hh:mm:ss')}")
            
        except Exception as e:
            self.statusBar().showMessage(f"Error refreshing tables: {str(e)}")
            # Try to reconnect on error
            try:
                self.conn = self._get_db_connection()
            except:
                pass
    
    def apply_filters(self, filters=None, table_name=None):
        """Apply filters by querying database instead of filtering UI data"""
        try:
            target_table_name = table_name or self.current_table_name
            
            if not target_table_name:
                print("No table specified for applying filters")
                return
            
            table = self.table_widgets.get(target_table_name)
            if table is None:
                print(f"Table '{target_table_name}' not found")
                return
            
            # Update filters if provided
            if filters is not None:
                self.table_filters[target_table_name] = filters
            else:
                filters = self.table_filters.get(target_table_name, {"search_text": "", "filters": []})
            
            # If no filters applied, refresh normally
            if not filters.get('search_text') and not filters.get('filters'):
                self.refresh_table(target_table_name)
                return
            
            # Save current selection before applying filters
            selected_rows_data = []
            if table.selectedItems():
                selected_rows = set()
                for item in table.selectedItems():
                    selected_rows.add(item.row())
                for row in selected_rows:
                    row_data = {}
                    for col in range(table.columnCount()):
                        header = table.horizontalHeaderItem(col).text()
                        item = table.item(row, col)
                        row_data[header] = item.text() if item else ""
                    selected_rows_data.append(row_data)
            
            # Build SQL query with filters
            where_conditions = []
            query_params = []
            
            # Handle search text (search across all columns)
            search_text = filters.get('search_text', '').strip()
            if search_text:
                # Get all column names for this table
                column_names = []
                for i in range(table.columnCount()):
                    header = table.horizontalHeaderItem(i)
                    if header:
                        column_names.append(header.text())
                
                if column_names:
                    search_conditions = []
                    for col in column_names:
                        search_conditions.append(f"{col} LIKE ?")
                        query_params.append(f"%{search_text}%")
                    where_conditions.append(f"({' OR '.join(search_conditions)})")
            
            # Handle column filters
            for f in filters.get('filters', []):
                if not isinstance(f, dict):
                    continue
                    
                col_name = f.get('column', '')
                operator = f.get('operator', 'contains')
                value = f.get('value', '')
                
                if not col_name:
                    continue
                    
                # Build condition based on operator
                if operator == "contains":
                    where_conditions.append(f"{col_name} LIKE ?")
                    query_params.append(f"%{value}%")
                elif operator == "not contains":
                    where_conditions.append(f"{col_name} NOT LIKE ?")
                    query_params.append(f"%{value}%")
                elif operator == "equals":
                    where_conditions.append(f"{col_name} = ?")
                    query_params.append(value)
                elif operator == "not equals":
                    where_conditions.append(f"{col_name} != ?")
                    query_params.append(value)
                elif operator in [">", ">=", "<", "<="]:
                    where_conditions.append(f"{col_name} {operator} ?")
                    try:
                        query_params.append(float(value))
                    except ValueError:
                        query_params.append(value)
                elif operator == "is empty":
                    where_conditions.append(f"({col_name} IS NULL OR {col_name} = '')")
                elif operator == "is not empty":
                    where_conditions.append(f"({col_name} IS NOT NULL AND {col_name} != '')")
                elif operator == "starts with":
                    where_conditions.append(f"{col_name} LIKE ?")
                    query_params.append(f"{value}%")
                elif operator == "ends with":
                    where_conditions.append(f"{col_name} LIKE ?")
                    query_params.append(f"%{value}")
            
            # Build final query
            table_mapping = {
                "MES Data": "mes_data",
                "VIN Processed": "VIN_PROCESSED", 
                "Reprint": "reprint",
                "Final Processed": "FINAL_PROCESSED"
            }
            
            db_table = table_mapping.get(target_table_name)
            if not db_table:
                return
            
            base_query = f"SELECT TOP 200 * FROM {db_table}"
            if where_conditions:
                base_query += " WHERE " + " AND ".join(where_conditions)
            base_query += " ORDER BY id DESC"
            
            # Execute filtered query
            cursor = self.conn.cursor()
            cursor.execute(base_query, query_params)
            filtered_rows = cursor.fetchall()
            
            # Clear and populate table with filtered results
            table.setRowCount(0)
            
            if filtered_rows:
                # Ensure columns are set
                if table.columnCount() == 0:
                    columns = [column[0] for column in cursor.description]
                    table.setColumnCount(len(columns))
                    table.setHorizontalHeaderLabels(columns)
                
                # Populate with filtered data
                for row_num, row_data in enumerate(filtered_rows):
                    table.insertRow(row_num)
                    for col_num, data in enumerate(row_data):
                        header = table.horizontalHeaderItem(col_num).text() if col_num < table.columnCount() else ""
                        display_value = str(data) if data is not None else ""
                        
                        if header and any(keyword in header.lower() for keyword in 
                                       ['received', 'processed', 'timestamp', 'time', 'date', 'at']):
                            display_value = format_timestamp(display_value)
                        
                        item = QTableWidgetItem(display_value)
                        table.setItem(row_num, col_num, item)
                
                # Restore selection after applying filters
                if selected_rows_data:
                    restored_count = 0
                    for row in range(table.rowCount()):
                        current_row_data = {}
                        for col in range(table.columnCount()):
                            header = table.horizontalHeaderItem(col).text()
                            item = table.item(row, col)
                            current_row_data[header] = item.text() if item else ""
                        
                        for selected_row_data in selected_rows_data:
                            if self._row_data_matches(current_row_data, selected_row_data):
                                for col in range(table.columnCount()):
                                    item = table.item(row, col)
                                    if item:
                                        item.setSelected(True)
                                restored_count += 1
                                break
                    
                    if restored_count > 0:
                        self.statusBar().showMessage(f"Applied filters to {target_table_name}. Found {len(filtered_rows)} records. {restored_count} selection(s) restored.")
                    else:
                        self.statusBar().showMessage(f"Applied filters to {target_table_name}. Found {len(filtered_rows)} records.")
                else:
                    self.statusBar().showMessage(f"Applied filters to {target_table_name}. Found {len(filtered_rows)} records.")
            else:
                self.statusBar().showMessage(f"No records found matching the filters in {target_table_name}.")
            
        except Exception as e:
            error_msg = f"Error applying database filters: {str(e)}"
            print(error_msg)
            # Fall back to UI filtering if database filtering fails
            self._apply_ui_filters(filters, table_name)

    def _apply_ui_filters(self, filters, table_name):
        """Fallback UI filtering (original method)"""
        try:
            table = self.table_widgets.get(table_name)
            if not table:
                return
                
            search_text = filters.get('search_text', '').lower()
            column_filters = filters.get('filters', [])
            
            row_count = table.rowCount()
            
            for row in range(row_count):
                should_show = True
                
                if search_text:
                    row_matches = False
                    for col in range(table.columnCount()):
                        item = table.item(row, col)
                        if item and search_text in item.text().lower():
                            row_matches = True
                            break
                    should_show = row_matches
                
                if should_show and column_filters:
                    for f in column_filters:
                        if not isinstance(f, dict):
                            continue
                            
                        col_name = f.get('column', '')
                        operator = f.get('operator', 'contains')
                        value = f.get('value', '').lower()
                        
                        col_idx = -1
                        for i in range(table.columnCount()):
                            header = table.horizontalHeaderItem(i)
                            if header and header.text() == col_name:
                                col_idx = i
                                break
                        
                        if col_idx == -1:
                            continue
                        
                        item = table.item(row, col_idx)
                        cell_value = item.text().lower() if item else ""
                        
                        # Apply filter logic
                        if operator == "contains":
                            if value not in cell_value:
                                should_show = False
                                break
                        elif operator == "not contains":
                            if value in cell_value:
                                should_show = False
                                break
                        elif operator == "equals":
                            if cell_value != value:
                                should_show = False
                                break
                        elif operator == "not equals":
                            if cell_value == value:
                                should_show = False
                                break
                        elif operator in [">", ">=", "<", "<="]:
                            try:
                                cell_num = float(cell_value) if cell_value else 0
                                filter_num = float(value) if value else 0
                                if operator == ">" and not (cell_num > filter_num):
                                    should_show = False
                                    break
                                elif operator == ">=" and not (cell_num >= filter_num):
                                    should_show = False
                                    break
                                elif operator == "<" and not (cell_num < filter_num):
                                    should_show = False
                                    break
                                elif operator == "<=" and not (cell_num <= filter_num):
                                    should_show = False
                                    break
                            except ValueError:
                                should_show = False
                                break
                        elif operator == "starts with":
                            if not cell_value.startswith(value):
                                should_show = False
                                break
                        elif operator == "ends with":
                            if not cell_value.endswith(value):
                                should_show = False
                                break
                        elif operator == "is empty":
                            if cell_value != "":
                                should_show = False
                                break
                        elif operator == "is not empty":
                            if cell_value == "":
                                should_show = False
                                break
                
                table.setRowHidden(row, not should_show)
                
            self.statusBar().showMessage(f"Applied UI filters to {table_name}")
            
        except Exception as e:
            print(f"Error in UI fallback filtering: {str(e)}")
    
    def refresh_table(self, table_name, limit=100, preserve_selection=True):
        """Refresh a specific table with selection preservation"""
        try:
            # Get the table widget
            table = self.table_widgets[table_name]
            
            # Save current selection before refresh
            selected_rows_data = []
            if preserve_selection and table.selectedItems():
                selected_rows = set()
                for item in table.selectedItems():
                    selected_rows.add(item.row())
                
                # Store the actual data from selected rows for matching
                for row in selected_rows:
                    row_data = {}
                    for col in range(table.columnCount()):
                        header = table.horizontalHeaderItem(col).text()
                        item = table.item(row, col)
                        row_data[header] = item.text() if item else ""
                    selected_rows_data.append(row_data)
            
            # Clear existing data
            table.setRowCount(0)
            
            # Get data from database
            cursor = self.conn.cursor()
            
            # Build query based on table name
            if table_name == "MES Data":
                query = "SELECT * FROM mes_data ORDER BY id DESC"
                if limit:
                    query = f"SELECT TOP {limit} * FROM mes_data ORDER BY id DESC"
                cursor.execute(query)
                rows = cursor.fetchall()
                
                # Get column names if this is the first time
                if not hasattr(self, 'mes_columns'):
                    self.mes_columns = [column[0] for column in cursor.description]
                
                # Set column headers if not set
                if table.columnCount() == 0:
                    table.setColumnCount(len(self.mes_columns))
                    table.setHorizontalHeaderLabels(self.mes_columns)
                
            elif table_name == "VIN Processed":
                query = "SELECT * FROM VIN_PROCESSED ORDER BY id DESC"
                if limit:
                    query = f"SELECT TOP {limit} * FROM VIN_PROCESSED ORDER BY id DESC"
                cursor.execute(query)
                rows = cursor.fetchall()
                
                # Get column names if this is the first time
                if not hasattr(self, 'vin_columns'):
                    self.vin_columns = [column[0] for column in cursor.description]
                
                # Set column headers if not set
                if table.columnCount() == 0:
                    table.setColumnCount(len(self.vin_columns))
                    table.setHorizontalHeaderLabels(self.vin_columns)
                
            elif table_name == "Reprint":
                query = "SELECT * FROM reprint ORDER BY id DESC"
                if limit:
                    query = f"SELECT TOP {limit} * FROM reprint ORDER BY id DESC"
                cursor.execute(query)
                rows = cursor.fetchall()
                
                # Get column names if this is the first time
                if not hasattr(self, 'reprint_columns'):
                    self.reprint_columns = [column[0] for column in cursor.description]
                
                # Set column headers if not set
                if table.columnCount() == 0:
                    table.setColumnCount(len(self.reprint_columns))
                    table.setHorizontalHeaderLabels(self.reprint_columns)
                
            elif table_name == "Final Processed":
                query = "SELECT * FROM FINAL_PROCESSED ORDER BY id DESC"
                if limit:
                    query = f"SELECT TOP {limit} * FROM FINAL_PROCESSED ORDER BY id DESC"
                cursor.execute(query)
                rows = cursor.fetchall()
                
                # Get column names if this is the first time
                if not hasattr(self, 'final_columns'):
                    self.final_columns = [column[0] for column in cursor.description]
                
                # Set column headers if not set
                if table.columnCount() == 0:
                    table.setColumnCount(len(self.final_columns))
                    table.setHorizontalHeaderLabels(self.final_columns)
            
            # Populate table
            for row_num, row_data in enumerate(rows):
                table.insertRow(row_num)
                for col_num, data in enumerate(row_data):
                    # Get column header to check if it's a timestamp column
                    header = table.horizontalHeaderItem(col_num).text() if col_num < table.columnCount() else ""
                    
                    # Format the data for display
                    display_value = str(data) if data is not None else ""
                    
                    # Check if this column is a timestamp column and format accordingly
                    if header and any(keyword in header.lower() for keyword in 
                                   ['received', 'processed', 'timestamp', 'time', 'date', 'at']):
                        display_value = format_timestamp(display_value)
                    
                    item = QTableWidgetItem(display_value)
                    table.setItem(row_num, col_num, item)
            
            # Restore selection after refresh
            if preserve_selection and selected_rows_data:
                restored_count = 0
                for row in range(table.rowCount()):
                    current_row_data = {}
                    for col in range(table.columnCount()):
                        header = table.horizontalHeaderItem(col).text()
                        item = table.item(row, col)
                        current_row_data[header] = item.text() if item else ""
                    
                    # Check if this row matches any of the previously selected rows
                    for selected_row_data in selected_rows_data:
                        if self._row_data_matches(current_row_data, selected_row_data):
                            # Select all columns in this row
                            for col in range(table.columnCount()):
                                item = table.item(row, col)
                                if item:
                                    item.setSelected(True)
                            restored_count += 1
                            break
                
                if restored_count > 0:
                    self.statusBar().showMessage(f"{table_name} refreshed with {len(rows)} records. {restored_count} selection(s) restored.")
                else:
                    self.statusBar().showMessage(f"{table_name} refreshed with {len(rows)} records")
            else:
                self.statusBar().showMessage(f"{table_name} refreshed with {len(rows)} records")
            
            # Apply filters after populating
            if table_name in self.table_filters:
                self.apply_filters(None, table_name)
            
        except Exception as e:
            self.statusBar().showMessage(f"Error refreshing {table_name}: {str(e)}")
    
    def _row_data_matches(self, row1, row2):
        """Check if two row data dictionaries match (for selection preservation)"""
        # Compare key fields that are likely to be unique
        key_fields = ['id', 'vin', 'barcode', 'serial_number']
        
        for key in key_fields:
            if key in row1 and key in row2:
                if row1[key] and row2[key] and row1[key] == row2[key]:
                    return True
        
        # If no key fields match, compare all fields
        return row1 == row2
    
    def move_to_reprint(self):
        """Move selected rows from any source table to Reprint table"""
        table, table_name = self.get_current_table()
        if not table or not table_name:
            QMessageBox.warning(self, "No Table Selected", "Please select a table first.")
            return
            
        if table_name == "Reprint":
            QMessageBox.information(self, "Invalid Operation", "Cannot move rows from Reprint table to itself.")
            return
            
        self.move_selected_to_reprint(table_name)
    
    def move_selected_to_reprint(self, source_table_name):
        """Move selected rows from source table to Reprint table"""
        try:
            source_table = self.table_widgets[source_table_name]
            selected_items = source_table.selectedItems()
            
            if not selected_items:
                QMessageBox.warning(self, "No Selection", f"Please select rows from {source_table_name} to move to Reprint.")
                return
            
            # Get unique selected rows
            selected_rows = set()
            for item in selected_items:
                selected_rows.add(item.row())
            
            # Get source table data structure
            source_headers = []
            for col in range(source_table.columnCount()):
                header = source_table.horizontalHeaderItem(col).text()
                source_headers.append(header)
            
            # Get the actual data from selected rows
            selected_data = []
            for row in selected_rows:
                row_data = {}
                for col, header in enumerate(source_headers):
                    item = source_table.item(row, col)
                    row_data[header] = item.text() if item else ""
                selected_data.append(row_data)
            
            # Confirm movement
            reply = QMessageBox.question(
                self,
                "Confirm Move to Reprint",
                f"Are you sure you want to move {len(selected_rows)} selected row(s) from {source_table_name} to Reprint table?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            
            if reply != QMessageBox.Yes:
                return
            
            cursor = self.conn.cursor()
            moved_count = 0
            
            # Process each selected row
            for row_data in selected_data:
                # Insert into reprint table
                try:
                    # Exclude ID column from insert (let SQL Server auto-generate it)
                    columns_to_insert = [header for header in source_headers if header.lower() != 'id']
                    
                    if not columns_to_insert:
                        continue
                    
                    # Build INSERT query for reprint table (excluding ID)
                    columns = ", ".join(columns_to_insert)
                    placeholders = ", ".join(["?" for _ in columns_to_insert])
                    query = f"INSERT INTO reprint ({columns}) VALUES ({placeholders})"
                    
                    # Prepare values (excluding ID)
                    values = [row_data[header] for header in columns_to_insert]
                    
                    # Execute insert
                    cursor.execute(query, values)
                    moved_count += 1
                    
                except Exception as e:
                    print(f"Error moving row to reprint: {str(e)}")
                    continue
            
            self.conn.commit()
            
            # Refresh both tables to show changes - preserve selection in source table
            self.refresh_table(source_table_name, preserve_selection=True)
            self.refresh_table("Reprint")
            
            QMessageBox.information(self, "Success", 
                                  f"Successfully moved {moved_count} row(s) to Reprint table.")
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to move rows to Reprint: {str(e)}")
            self.conn.rollback()
    
    def clear_reprint_table(self):
        """Clear all data from Reprint table"""
        try:
            reply = QMessageBox.question(
                self,
                "Confirm Clear Reprint Table",
                "Are you sure you want to clear all data from the Reprint table?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                cursor = self.conn.cursor()
                cursor.execute("DELETE FROM reprint")
                self.conn.commit()
                
                self.refresh_table("Reprint")
                QMessageBox.information(self, "Success", "Reprint table cleared successfully.")
                
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to clear Reprint table: {str(e)}")
            self.conn.rollback()
    
    def toggle_auto_refresh(self):
        """Toggle auto-refresh on/off"""
        if self.refresh_timer.isActive():
            self.refresh_timer.stop()
            self.auto_refresh_action.setText("Auto-refresh (Off)")
        else:
            self.refresh_timer.start(self.refresh_interval)
            self.auto_refresh_action.setText(f"Auto-refresh ({self.refresh_interval//1000}s)")
        self.auto_refresh_action.setChecked(self.refresh_timer.isActive())
    
    def show_filter_dialog(self, table_name=None):
        """Show filter dialog for the specified or current table"""
        try:
            # Get the table widget and name
            if table_name is None:
                table, table_name = self.get_current_table()
                if not table or not table_name:
                    QMessageBox.warning(self, "No Table Selected", 
                                     "Please select a table first by clicking on it.")
                    return
            else:
                table = self.table_widgets.get(table_name)
                if not table:
                    QMessageBox.warning(self, "Error", 
                                     f"Table '{table_name}' not found.")
                    return

            # Store the current table name for filtering
            self.current_table_name = table_name

            # Get column names for the filter dialog
            columns = []
            for col in range(table.columnCount()):
                header = table.horizontalHeaderItem(col)
                if header and header.text().strip():
                    columns.append(header.text())

            if not columns:
                QMessageBox.warning(self, "Error", 
                                 "No valid column headers found in the table.")
                return

            # Create and show filter dialog
            dialog = FilterDialog(self, columns, table_name)
            
            # Load existing filters if any
            current_filters = self.table_filters.get(table_name, 
                                                  {"search_text": "", "filters": []})
            
            # Set search text
            dialog.search_edit.setText(current_filters.get("search_text", ""))
            
            # Clear any existing filter rows (except the first one)
            while dialog.filters_layout.count() > 1:
                item = dialog.filters_layout.takeAt(1)
                if item.widget():
                    item.widget().deleteLater()
            
            # Add saved filters
            for f in current_filters.get("filters", []):
                if isinstance(f, dict):  # Ensure it's a dictionary
                    dialog.add_filter_row(
                        f.get("column", columns[0] if columns else ""),
                        f.get("operator", "contains"),
                        f.get("value", "")
                    )
            
            # Show dialog and process results
            if dialog.exec_() == QDialog.Accepted:
                # Get filters from dialog
                search_text = dialog.search_edit.text().strip()
                filters = dialog.get_filters()
                
                # Update filters for this table
                self.table_filters[table_name] = {
                    "search_text": search_text,
                    "filters": filters
                }
                
                # Apply filters
                self.apply_filters(filters, table_name)
                
        except Exception as e:
            QMessageBox.critical(self, "Error", 
                               f"Failed to show filter dialog: {str(e)}")
            print(f"Error in show_filter_dialog: {str(e)}")
    
    def get_current_table(self):
        """Get the currently focused table widget and its name"""
        # Check all tables to see which one has selection or focus
        for name, widget in self.table_widgets.items():
            if widget.hasFocus() or widget.selectedItems():
                return widget, name
        
        # If no table has focus or selection, check which table widget is under cursor
        cursor_pos = self.mapFromGlobal(QCursor.pos())
        for name, widget in self.table_widgets.items():
            if widget.geometry().contains(cursor_pos):
                return widget, name
        
        # If still no table found, return the first table as default
        if self.table_widgets:
            first_name = list(self.table_widgets.keys())[0]
            return self.table_widgets[first_name], first_name
            
        return None, None
        
    def edit_selected_row(self, table_name=None):
        """Edit the selected row in the specified table with improved UI"""
        if table_name is None:
            table, table_name = self.get_current_table()
        else:
            table = self.table_widgets.get(table_name)
            
        selected_items = table.selectedItems()
        
        if not selected_items:
            QMessageBox.information(self, "No Selection", "Please select a row to edit.")
            return
            
        # Get the selected row (assuming single selection mode)
        row = selected_items[0].row()
        
        # Get all data from the selected row
        row_data = {}
        for col in range(table.columnCount()):
            header = table.horizontalHeaderItem(col).text()
            cell = table.item(row, col)
            row_data[header] = cell.text() if cell else ""
        
        # Create and show edit dialog
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Edit {table_name} - ID: {row_data.get('id', 'N/A')}")
        dialog.setMinimumWidth(600)
        
        # Create scroll area for the form
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        
        # Create widget that contains the form
        form_widget = QWidget()
        layout = QFormLayout(form_widget)
        
        # Create form fields for each column
        self.edit_widgets = {}
        for header, value in row_data.items():
            if header.lower() == 'id':  # Skip ID field as it's read-only
                continue
                
            label = QLabel(header)
            
            # Check if the column name suggests it's a date/time field
            if any(term in header.lower() for term in ['date', 'time', 'timestamp']):
                # Create a widget with line edit and calendar button
                widget = QWidget()
                hbox = QHBoxLayout(widget)
                hbox.setContentsMargins(0, 0, 0, 0)
                
                line_edit = QLineEdit(value)
                btn_calendar = QPushButton("📅")
                btn_calendar.setFixedWidth(30)
                
                def show_calendar(edit_field):
                    calendar = QCalendarWidget()
                    calendar.setWindowModality(Qt.ApplicationModal)
                    calendar.setGridVisible(True)
                    
                    # Try to set the current date from the field value
                    try:
                        date_text = edit_field.text().strip()
                        if date_text:
                            date = QDate.fromString(date_text.split()[0], "yyyy-MM-dd")
                            if date.isValid():
                                calendar.setSelectedDate(date)
                    except Exception as e:
                        print(f"Error setting calendar date: {e}")
                    
                    def on_date_selected():
                        selected_date = calendar.selectedDate().toString("yyyy-MM-dd")
                        current_time = QTime.currentTime().toString("hh:mm:ss")
                        edit_field.setText(f"{selected_date} {current_time}")
                        calendar.close()
                    
                    # Connect the selectionChanged signal to update the date
                    calendar.selectionChanged.connect(on_date_selected)
                    
                    # Add OK button to confirm selection
                    btn_ok = QPushButton("OK")
                    btn_ok.clicked.connect(on_date_selected)
                    
                    # Layout for calendar and button
                    layout = QVBoxLayout()
                    layout.addWidget(calendar)
                    layout.addWidget(btn_ok)
                    
                    # Create dialog to hold the calendar
                    dialog = QDialog()
                    dialog.setLayout(layout)
                    dialog.setWindowTitle("Select Date")
                    
                    # Position the dialog below the button
                    btn_pos = btn_calendar.mapToGlobal(btn_calendar.rect().bottomLeft())
                    dialog.setGeometry(btn_pos.x(), btn_pos.y(), 350, 300)
                    dialog.exec_()
                
                btn_calendar.clicked.connect(lambda checked, e=line_edit: show_calendar(e))
                
                hbox.addWidget(line_edit)
                hbox.addWidget(btn_calendar)
                
                self.edit_widgets[header] = line_edit
                layout.addRow(label, widget)
            else:
                # Regular text field
                line_edit = QLineEdit(value)
                self.edit_widgets[header] = line_edit
                layout.addRow(label, line_edit)
        
        # Add the form to the scroll area
        scroll.setWidget(form_widget)
        
        # Create main layout
        main_layout = QVBoxLayout(dialog)
        main_layout.addWidget(scroll)
        
        # Add buttons
        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)
        main_layout.addWidget(button_box)
        
        # Set dialog size and position
        screen = QApplication.primaryScreen().geometry()
        dialog.setGeometry(
            (screen.width() - 650) // 2,  # Center horizontally
            (screen.height() - 600) // 2,  # Center vertically
            650,  # Width
            min(600, screen.height() - 100)  # Max height is screen height - 100px
        )
        
        if dialog.exec_() == QDialog.Accepted:
            try:
                cursor = self.conn.cursor()
                
                # Build the update query
                set_clause = ", ".join([f"{k} = ?" for k in self.edit_widgets.keys()])
                query = f"UPDATE {table_name.replace(' ', '_')} SET {set_clause} WHERE id = ?"
                
                # Prepare values for the query
                values = [w.text() for w in self.edit_widgets.values()]
                values.append(row_data['id'])  # Add ID for WHERE clause
                
                # Execute the update
                cursor.execute(query, values)
                self.conn.commit()
                
                # Refresh the table to show changes
                self.refresh_table(table_name)
                
                QMessageBox.information(self, "Success", "Record updated successfully!")
                
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to update record: {str(e)}")
                self.conn.rollback()
    
    def delete_selected_row(self, table_name=None):
        """Delete the selected row from the specified table"""
        if table_name is None:
            _, table_name = self.get_current_table()
            
        # Get the table widget
        table = self.table_widgets.get(table_name)
        if not table:
            QMessageBox.warning(self, "Error", f"Table '{table_name}' not found.")
            return
            
        selected_items = table.selectedItems()
        
        if not selected_items:
            QMessageBox.warning(self, "No Selection", "Please select a row to delete.")
            return
            
        # Get the selected row (assuming single selection mode)
        row = selected_items[0].row()
        
        # Get the ID of the selected row (assuming first column is ID)
        item_id = table.item(row, 0).text()
        
        # Confirm deletion
        reply = QMessageBox.question(
            self, 
            "Confirm Deletion", 
            f"Are you sure you want to delete this record from {table_name}?\nID: {item_id}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            try:
                cursor = self.conn.cursor()
                cursor.execute(f"DELETE FROM {table_name.replace(' ', '_')} WHERE id = ?", item_id)
                self.conn.commit()
                
                # Remove the row from the table
                table.removeRow(row)
                self.statusBar().showMessage(f"Record {item_id} deleted from {table_name}")
                
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to delete record: {str(e)}")
                self.conn.rollback()
    
    def closeEvent(self, event):
        """Handle application close event"""
        # Stop the refresh timer
        if hasattr(self, 'refresh_timer') and self.refresh_timer.isActive():
            self.refresh_timer.stop()
        
        # Close database connection
        if hasattr(self, 'conn') and self.conn:
            self.conn.close()
        
        event.accept()


def main():
    app = QApplication(sys.argv)
    
    # Set application style
    app.setStyle('Fusion')
    
    # Create and show the main window
    window = TableMonitorApp()
    window.show()
    
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()