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
from PyQt5.QtCore import Qt, QTimer, QDateTime, QDate, QTime, QSize, QEvent, QObject, QPoint, pyqtSignal, QRect, QSettings, QThread, QMutex, QWaitCondition
from PyQt5.QtGui import QIcon, QColor, QFont, QPixmap, QPainter, QPen, QBrush, QLinearGradient, QPalette, QTextCursor, QTextCharFormat, QTextFormat, QSyntaxHighlighter, QTextDocument, QTextDocumentFragment
import re
import time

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
    pattern = r'(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}\.\d{3})\d{4}'
    
    # Check if the value matches the pattern with 7-digit milliseconds
    match = re.match(pattern, value_str)
    if match:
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
    
    return value_str

class DatabaseWorker(QThread):
    """Worker thread for all database operations"""
    data_loaded = pyqtSignal(str, list, list)  # table_name, rows, columns
    operation_finished = pyqtSignal(str, bool, str)  # operation_type, success, message
    
    def __init__(self):
        super().__init__()
        self.conn_str = get_sqlserver_conn_str()
        self.mutex = QMutex()
        self.tasks = []
        self.active = True
        
    def add_task(self, task_type, **kwargs):
        """Add a task to the queue"""
        self.mutex.lock()
        self.tasks.append((task_type, kwargs))
        self.mutex.unlock()
        
    def stop(self):
        """Stop the worker thread"""
        self.active = False
        self.wait()
        
    def run(self):
        """Main thread loop"""
        while self.active:
            self.mutex.lock()
            if self.tasks:
                task_type, kwargs = self.tasks.pop(0)
                self.mutex.unlock()
                
                try:
                    if task_type == 'load_data':
                        self._load_data(**kwargs)
                    elif task_type == 'apply_filters':
                        self._apply_filters(**kwargs)
                    elif task_type == 'today_data':
                        self._load_today_data(**kwargs)
                    elif task_type == 'update_record':
                        self._update_record(**kwargs)
                    elif task_type == 'delete_record':
                        self._delete_record(**kwargs)
                    elif task_type == 'move_to_reprint':
                        self._move_to_reprint(**kwargs)
                    elif task_type == 'clear_reprint':
                        self._clear_reprint(**kwargs)
                except Exception as e:
                    print(f"Error in database worker: {str(e)}")
            else:
                self.mutex.unlock()
                time.sleep(0.01)  # Small delay to prevent busy waiting
    
    def _load_data(self, table_name, limit=500, today_filter=False):
        """Load data from database"""
        try:
            conn = pyodbc.connect(self.conn_str)
            cursor = conn.cursor()
            
            table_mapping = {
                "MES Data": "mes_data",
                "VIN Processed": "VIN_PROCESSED",
                "Reprint": "reprint",
                "Final Processed": "FINAL_PROCESSED"
            }
            
            db_table = table_mapping.get(table_name)
            if not db_table:
                return
            
            if today_filter:
                query = self._build_today_query(db_table, limit)
            else:
                query = f"SELECT TOP {limit} * FROM {db_table} ORDER BY id DESC"
            
            cursor.execute(query)
            rows = cursor.fetchall()
            columns = [column[0] for column in cursor.description]
            
            conn.close()
            
            self.data_loaded.emit(table_name, rows, columns)
            
        except Exception as e:
            print(f"Error loading data for {table_name}: {str(e)}")
    
    def _apply_filters(self, table_name, filters, limit=1000, today_filter=False):
        """Apply filters to database query"""
        try:
            conn = pyodbc.connect(self.conn_str)
            cursor = conn.cursor()
            
            table_mapping = {
                "MES Data": "mes_data",
                "VIN Processed": "VIN_PROCESSED",
                "Reprint": "reprint",
                "Final Processed": "FINAL_PROCESSED"
            }
            
            db_table = table_mapping.get(table_name)
            if not db_table:
                return
            
            # Build WHERE conditions
            where_conditions = []
            query_params = []
            
            search_text = filters.get('search_text', '').strip()
            if search_text:
                # Get column names from database
                cursor.execute(f"SELECT TOP 1 * FROM {db_table}")
                columns_info = cursor.description
                column_names = [column[0] for column in columns_info]
                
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
                elif operator == "between" and " to " in value:
                    date_parts = value.split(" to ")
                    if len(date_parts) == 2:
                        where_conditions.append(f"{col_name} BETWEEN ? AND ?")
                        query_params.append(date_parts[0].strip())
                        query_params.append(date_parts[1].strip())
            
            # Build final query
            base_query = f"SELECT TOP {limit} * FROM {db_table}"
            
            if where_conditions:
                base_query += " WHERE " + " AND ".join(where_conditions)
            
            # Add today filter if enabled
            if today_filter:
                today_condition = self._get_today_condition(table_name)
                if where_conditions:
                    base_query += f" AND {today_condition}"
                else:
                    base_query += f" WHERE {today_condition}"
            
            base_query += " ORDER BY id DESC"
            
            cursor.execute(base_query, query_params)
            rows = cursor.fetchall()
            columns = [column[0] for column in cursor.description]
            
            conn.close()
            
            self.data_loaded.emit(table_name, rows, columns)
            
        except Exception as e:
            print(f"Error applying filters for {table_name}: {str(e)}")
    
    def _load_today_data(self, table_name, limit=1000):
        """Load today's data"""
        self._load_data(table_name, limit, today_filter=True)
    
    def _build_today_query(self, db_table, limit):
        """Build query for today's data"""
        if db_table == "mes_data":
            return f"""
            SELECT TOP {limit} * FROM {db_table} 
            WHERE (
                CAST(received_at AS DATE) = CAST(GETDATE() AS DATE)
                OR CAST(processed_at AS DATE) = CAST(GETDATE() AS DATE)
                OR CAST(timestamp AS DATE) = CAST(GETDATE() AS DATE)
                OR CAST(created_date AS DATE) = CAST(GETDATE() AS DATE)
            )
            ORDER BY id DESC
            """
        elif db_table == "VIN_PROCESSED":
            return f"""
            SELECT TOP {limit} * FROM {db_table} 
            WHERE (
                CAST(processed_at AS DATE) = CAST(GETDATE() AS DATE)
                OR CAST(timestamp AS DATE) = CAST(GETDATE() AS DATE)
                OR CAST(created_date AS DATE) = CAST(GETDATE() AS DATE)
            )
            ORDER BY id DESC
            """
        elif db_table == "reprint":
            return f"""
            SELECT TOP {limit} * FROM {db_table} 
            WHERE CAST(created_date AS DATE) = CAST(GETDATE() AS DATE)
            ORDER BY id DESC
            """
        elif db_table == "FINAL_PROCESSED":
            return f"""
            SELECT TOP {limit} * FROM {db_table} 
            WHERE (
                CAST(processed_at AS DATE) = CAST(GETDATE() AS DATE)
                OR CAST(timestamp AS DATE) = CAST(GETDATE() AS DATE)
            )
            ORDER BY id DESC
            """
        else:
            return f"SELECT TOP {limit} * FROM {db_table} ORDER BY id DESC"
    
    def _get_today_condition(self, table_name):
        """Get SQL condition for today's data"""
        if table_name == "MES Data":
            return """
            (CAST(received_at AS DATE) = CAST(GETDATE() AS DATE)
            OR CAST(processed_at AS DATE) = CAST(GETDATE() AS DATE)
            OR CAST(timestamp AS DATE) = CAST(GETDATE() AS DATE)
            OR CAST(created_date AS DATE) = CAST(GETDATE() AS DATE))
            """
        elif table_name == "VIN Processed":
            return """
            (CAST(processed_at AS DATE) = CAST(GETDATE() AS DATE)
            OR CAST(timestamp AS DATE) = CAST(GETDATE() AS DATE)
            OR CAST(created_date AS DATE) = CAST(GETDATE() AS DATE))
            """
        elif table_name == "Reprint":
            return "CAST(created_date AS DATE) = CAST(GETDATE() AS DATE)"
        elif table_name == "Final Processed":
            return """
            (CAST(processed_at AS DATE) = CAST(GETDATE() AS DATE)
            OR CAST(timestamp AS DATE) = CAST(GETDATE() AS DATE))
            """
        return "1=1"
    
    def _update_record(self, table_name, row_data, edit_widgets):
        """Update a record in database"""
        try:
            conn = pyodbc.connect(self.conn_str)
            cursor = conn.cursor()
            
            table_mapping = {
                "MES Data": "mes_data",
                "VIN Processed": "VIN_PROCESSED",
                "Reprint": "reprint",
                "Final Processed": "FINAL_PROCESSED"
            }
            
            db_table = table_mapping.get(table_name)
            if not db_table:
                return
            
            set_clause = ", ".join([f"{k} = ?" for k in edit_widgets.keys()])
            query = f"UPDATE {db_table} SET {set_clause} WHERE id = ?"
            
            values = [w.text() for w in edit_widgets.values()]
            values.append(row_data['id'])
            
            cursor.execute(query, values)
            conn.commit()
            conn.close()
            
            self.operation_finished.emit('update', True, "Record updated successfully!")
            
        except Exception as e:
            self.operation_finished.emit('update', False, f"Failed to update record: {str(e)}")
    
    def _delete_record(self, table_name, item_id):
        """Delete a record from database"""
        try:
            conn = pyodbc.connect(self.conn_str)
            cursor = conn.cursor()
            
            table_mapping = {
                "MES Data": "mes_data",
                "VIN Processed": "VIN_PROCESSED",
                "Reprint": "reprint",
                "Final Processed": "FINAL_PROCESSED"
            }
            
            db_table = table_mapping.get(table_name)
            if not db_table:
                return
            
            cursor.execute(f"DELETE FROM {db_table} WHERE id = ?", item_id)
            conn.commit()
            conn.close()
            
            self.operation_finished.emit('delete', True, f"Record {item_id} deleted successfully!")
            
        except Exception as e:
            self.operation_finished.emit('delete', False, f"Failed to delete record: {str(e)}")
    
    def _move_to_reprint(self, source_table_name, selected_data, source_headers):
        """Move records to reprint table"""
        try:
            conn = pyodbc.connect(self.conn_str)
            cursor = conn.cursor()
            
            moved_count = 0
            
            for row_data in selected_data:
                try:
                    columns_to_insert = [header for header in source_headers if header.lower() != 'id']
                    
                    if not columns_to_insert:
                        continue
                    
                    columns = ", ".join(columns_to_insert)
                    placeholders = ", ".join(["?" for _ in columns_to_insert])
                    query = f"INSERT INTO reprint ({columns}) VALUES ({placeholders})"
                    
                    values = [row_data[header] for header in columns_to_insert]
                    
                    cursor.execute(query, values)
                    moved_count += 1
                    
                except Exception as e:
                    print(f"Error moving row to reprint: {str(e)}")
                    continue
            
            conn.commit()
            conn.close()
            
            self.operation_finished.emit('move_to_reprint', True, f"Successfully moved {moved_count} row(s) to Reprint table.")
            
        except Exception as e:
            self.operation_finished.emit('move_to_reprint', False, f"Failed to move rows to Reprint: {str(e)}")
    
    def _clear_reprint(self):
        """Clear reprint table"""
        try:
            conn = pyodbc.connect(self.conn_str)
            cursor = conn.cursor()
            
            cursor.execute("DELETE FROM reprint")
            conn.commit()
            conn.close()
            
            self.operation_finished.emit('clear_reprint', True, "Reprint table cleared successfully!")
            
        except Exception as e:
            self.operation_finished.emit('clear_reprint', False, f"Failed to clear Reprint table: {str(e)}")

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
        layout.addWidget(self.scroll_area, 1)
        layout.addWidget(button_box)
        
        # Add initial filter row
        self.add_filter_row()
    
    def add_filter_row(self, column="", operator="contains", value=""):
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        
        # Column selector
        column_combo = QComboBox()
        column_combo.addItem("", "")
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
        
        value_edit = QLineEdit(value)
        value_container.layout().addWidget(value_edit)
        
        def update_operators_and_widget(col_name):
            while value_container.layout().count():
                item = value_container.layout().takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            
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
            
            is_timestamp = col_name and any(keyword in col_name.lower() for keyword in 
                                      ["date", "time", "at", "timestamp", "processed", "received"])
            
            if is_timestamp:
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
                
                date_edit = QDateTimeEdit()
                date_edit.setCalendarPopup(True)
                date_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
                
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
                value_edit = QLineEdit(value)
                value_container.layout().addWidget(value_edit)
            
            operator_combo.clear()
            for text, data in operators:
                operator_combo.addItem(text, data)
            
            if operator and operator in [op[1] for op in operators]:
                idx = operator_combo.findData(operator)
                if idx >= 0:
                    operator_combo.setCurrentIndex(idx)
            elif operators:
                operator_combo.setCurrentIndex(0)
            
            row.value_widget = value_edit
        
        update_operators_and_widget(column)
        
        column_combo.currentTextChanged.connect(update_operators_and_widget)
        
        def on_operator_changed(op):
            if not hasattr(row, 'value_widget'):
                return
                
            if op == "between" and isinstance(row.value_widget, QDateTimeEdit):
                range_container = QWidget()
                range_layout = QHBoxLayout(range_container)
                range_layout.setContentsMargins(0, 0, 0, 0)
                
                date1 = QDateTimeEdit()
                date1.setCalendarPopup(True)
                date1.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
                
                and_label = QLabel("and")
                
                date2 = QDateTimeEdit()
                date2.setCalendarPopup(True)
                date2.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
                date2.setDateTime(date1.dateTime().addDays(1))
                
                range_layout.addWidget(date1)
                range_layout.addWidget(and_label)
                range_layout.addWidget(date2)
                
                current_widget = value_container.layout().takeAt(0).widget()
                if current_widget:
                    current_widget.deleteLater()
                value_container.layout().addWidget(range_container)
                
                row.value_widget = range_container
                row.date1 = date1
                row.date2 = date2
            elif hasattr(row, 'date1'):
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
        
        remove_btn = QPushButton("✕")
        remove_btn.setMaximumWidth(30)
        remove_btn.clicked.connect(lambda: self.remove_filter_row(row))
        
        row_layout.addWidget(column_combo, 2)
        row_layout.addWidget(operator_combo, 1)
        row_layout.addWidget(value_container, 2)
        row_layout.addWidget(remove_btn)
        
        self.filters_layout.addWidget(row)
        
        row.column_combo = column_combo
        row.operator_combo = operator_combo
        row.value_container = value_container
        
        return row
    
    def remove_filter_row(self, row):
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
            
            if not hasattr(row, 'value_container') or row.value_container.layout().count() == 0:
                continue
                
            value_widget = row.value_container.layout().itemAt(0).widget()
            
            if isinstance(value_widget, QDateTimeEdit):
                value = value_widget.dateTime().toString("yyyy-MM-dd HH:mm:ss")
            elif hasattr(row, 'date1'):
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
        try:
            if self.parent():
                filters = self.get_filters()
                self.parent().apply_filters(filters, self.table_name)
        except Exception as e:
            print(f"Error applying filters: {str(e)}")

    def apply_filters(self):
        try:
            if self.parent():
                filters = self.get_filters()
                self.parent().apply_filters(filters, self.table_name)
                self.accept()
        except Exception as e:
            print(f"Error applying filters: {str(e)}")

    def reset_filters(self):
        try:
            while self.filters_layout.count() > 1:
                row = self.filters_layout.itemAt(1).widget()
                if row:
                    self.filters_layout.removeWidget(row)
                    row.deleteLater()
            
            if self.filters_layout.count() > 0:
                first_row = self.filters_layout.itemAt(0).widget()
                if first_row:
                    if hasattr(first_row, 'column_combo'):
                        first_row.column_combo.setCurrentIndex(0)
                    if hasattr(first_row, 'operator_combo'):
                        first_row.operator_combo.setCurrentIndex(0)
                    
                    if hasattr(first_row, 'value_container') and hasattr(first_row.value_container, 'layout'):
                        layout = first_row.value_container.layout()
                        if layout and layout.count() > 0:
                            value_widget = layout.itemAt(0).widget()
                            if value_widget:
                                if isinstance(value_widget, QDateTimeEdit):
                                    value_widget.setDateTime(QDateTime.currentDateTime())
                                elif isinstance(value_widget, QLineEdit):
                                    value_widget.clear()
            
            if hasattr(self, 'search_edit'):
                self.search_edit.clear()
            
            self.filters = {}
            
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
        
        # Define important columns to show on the left (as per requirement)
        self.important_cols = ['trim_seq', 'vin_number', 'idtype_region', 'body_number', 'model_name', 'trim_line']
        self.imp_col_map = {
            "idtype_region": "region"
        }
        
        # Initialize database worker thread
        self.db_worker = DatabaseWorker()
        self.db_worker.data_loaded.connect(self.on_data_loaded)
        self.db_worker.operation_finished.connect(self.on_operation_finished)
        self.db_worker.start()
        
        # Store filter states
        self.table_filters = {
            "MES Data": {"search_text": "", "filters": []},
            "VIN Processed": {"search_text": "", "filters": []},
            "Reprint": {"search_text": "", "filters": []},
            "Final Processed": {"search_text": "", "filters": []}
        }
        
        self.current_table_name = None
        self.today_filter_enabled = False
        
        # Track pending operations
        self.pending_refreshes = set()
        
        # Setup UI first (fast)
        self._init_ui()
        
        # Start loading data in background with 500 rows
        self._start_background_loading()
        
        # Setup auto-refresh timer
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.refresh_all_tables)
        self.refresh_interval = 5000
        self.refresh_timer.start(self.refresh_interval)
    
    def _start_background_loading(self):
        """Start loading table data in background threads with 500 rows"""
        for table_name in self.table_widgets.keys():
            self.pending_refreshes.add(table_name)
            self.db_worker.add_task('load_data', table_name=table_name, limit=500, today_filter=False)
    
    def on_data_loaded(self, table_name, rows, columns):
        """Handle data loaded from background thread"""
        try:
            if table_name in self.pending_refreshes:
                self.pending_refreshes.remove(table_name)
            
            table = self.table_widgets[table_name]
            
            # Save current selection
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
            
            # Clear and populate table
            table.setRowCount(0)
            
            # Reorder columns: important columns first, then remaining columns
            reordered_columns = self._reorder_columns(columns)
            
            # Set column headers
            table.setColumnCount(len(reordered_columns))
            table.setHorizontalHeaderLabels(reordered_columns)
            
            # Create mapping from original column index to new column index
            column_mapping = {}
            for new_idx, col_name in enumerate(reordered_columns):
                original_idx = columns.index(col_name)
                column_mapping[original_idx] = new_idx
            
            # Populate table with data
            for row_num, row_data in enumerate(rows):
                table.insertRow(row_num)
                for original_idx, data in enumerate(row_data):
                    if original_idx in column_mapping:
                        new_idx = column_mapping[original_idx]
                        header = reordered_columns[new_idx]
                        display_value = str(data) if data is not None else ""
                        
                        if header and any(keyword in header.lower() for keyword in 
                                       ['received', 'processed', 'timestamp', 'time', 'date', 'at']):
                            display_value = format_timestamp(display_value)
                        
                        item = QTableWidgetItem(display_value)
                        table.setItem(row_num, new_idx, item)
            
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
                    self.statusBar().showMessage(f"{table_name} loaded: {len(rows)} records. {restored_count} selection(s) restored.")
                else:
                    self.statusBar().showMessage(f"{table_name} loaded: {len(rows)} records")
            else:
                self.statusBar().showMessage(f"{table_name} loaded: {len(rows)} records")
            
            # Apply existing filters if any
            if table_name in self.table_filters:
                filters = self.table_filters[table_name]
                if filters.get('search_text') or filters.get('filters'):
                    self.db_worker.add_task('apply_filters', 
                                          table_name=table_name, 
                                          filters=filters,
                                          limit=1000 if self.today_filter_enabled else 500,
                                          today_filter=self.today_filter_enabled)
            
        except Exception as e:
            print(f"Error populating {table_name}: {str(e)}")
    
    def _reorder_columns(self, columns):
        """Reorder columns to show important columns first"""
        # Create a copy of the original columns
        reordered = []
        
        # Add important columns that exist in the actual columns
        for imp_col in self.important_cols:
            # Check if the important column exists in the actual columns
            if imp_col in columns:
                reordered.append(imp_col)
            # Also check for mapped names
            elif imp_col in self.imp_col_map and self.imp_col_map[imp_col] in columns:
                reordered.append(self.imp_col_map[imp_col])
        
        # Add remaining columns that are not in important columns
        for col in columns:
            if col not in reordered and col not in self.imp_col_map.values():
                reordered.append(col)
        
        return reordered
    
    def on_operation_finished(self, operation_type, success, message):
        """Handle completed database operations"""
        if success:
            self.statusBar().showMessage(message)
            if operation_type in ['update', 'delete', 'move_to_reprint', 'clear_reprint']:
                # Refresh affected tables
                self.refresh_all_tables()
        else:
            QMessageBox.critical(self, "Error", message)
    
    def _init_ui(self):
        """Initialize UI quickly without loading data"""
        try:
            main_widget = QWidget()
            self.setCentralWidget(main_widget)
            main_layout = QVBoxLayout(main_widget)
            
            # Create toolbar
            self._create_toolbar()
            
            # Create status bar
            self.statusBar().showMessage("Loading 500 records per table...")
            
            # Create grid layout for tables
            grid_layout = QGridLayout()
            
            # Create empty table widgets (fast)
            self.mes_table = self._create_table_widget("MES Data")
            self.vin_processed_table = self._create_table_widget("VIN Processed")
            self.reprint_table = self._create_table_widget("Reprint")
            self.final_processed_table = self._create_table_widget("Final Processed")
            
            # Add tables to grid
            grid_layout.addWidget(self._create_table_group("MES Data", self.mes_table), 0, 0)
            grid_layout.addWidget(self._create_table_group("VIN Processed", self.vin_processed_table), 0, 1)
            grid_layout.addWidget(self._create_table_group("Reprint", self.reprint_table), 1, 0)
            grid_layout.addWidget(self._create_table_group("Final Processed", self.final_processed_table), 1, 1)
            
            grid_layout.setRowStretch(0, 1)
            grid_layout.setRowStretch(1, 1)
            grid_layout.setColumnStretch(0, 1)
            grid_layout.setColumnStretch(1, 1)
            
            # Action buttons
            button_layout = QHBoxLayout()
            
            self.refresh_btn = QPushButton("Refresh All")
            self.refresh_btn.clicked.connect(self.refresh_all_tables)
            
            self.reprint_btn = QPushButton("Reprint Selected")
            self.reprint_btn.clicked.connect(self.move_to_reprint)
            
            button_layout.addWidget(self.refresh_btn)
            button_layout.addWidget(self.reprint_btn)
            button_layout.addStretch()
            
            main_layout.addLayout(grid_layout)
            main_layout.addLayout(button_layout)
            
            # Table widgets dictionary
            self.table_widgets = {
                "MES Data": self.mes_table,
                "VIN Processed": self.vin_processed_table,
                "Reprint": self.reprint_table,
                "Final Processed": self.final_processed_table
            }
            
            main_widget.setLayout(main_layout)
            
        except Exception as e:
            QMessageBox.critical(self, "UI Initialization Error", f"Failed to initialize UI: {str(e)}")
            raise
    
    def _create_toolbar(self):
        toolbar = self.addToolBar("Tools")
        
        refresh_action = QAction("Refresh All", self)
        refresh_action.setShortcut("F5")
        refresh_action.triggered.connect(self.refresh_all_tables)
        toolbar.addAction(refresh_action)
        
        self.auto_refresh_action = QAction("Auto-refresh (5s)", self, checkable=True)
        self.auto_refresh_action.setChecked(True)
        self.auto_refresh_action.triggered.connect(self.toggle_auto_refresh)
        toolbar.addAction(self.auto_refresh_action)
        
        toolbar.addSeparator()
        
        self.today_filter_action = QAction("Show Today's Data", self, checkable=True)
        self.today_filter_action.setChecked(False)
        self.today_filter_action.triggered.connect(self.toggle_today_filter)
        toolbar.addAction(self.today_filter_action)
        
        toolbar.addSeparator()
        
        edit_action = QAction("Edit Selected", self)
        edit_action.triggered.connect(lambda: self.edit_selected_row())
        toolbar.addAction(edit_action)
        
        delete_action = QAction("Delete Selected", self)
        delete_action.triggered.connect(lambda: self.delete_selected_row())
        toolbar.addAction(delete_action)
        
        toolbar.addSeparator()
        
        filter_action = QAction("Filter", self)
        filter_action.triggered.connect(self.show_filter_dialog)
        toolbar.addAction(filter_action)
    
    def toggle_today_filter(self, enabled):
        self.today_filter_enabled = enabled
        if enabled:
            self.statusBar().showMessage("Loading today's data (up to 1000 records)...")
            self.apply_today_filter()
        else:
            self.statusBar().showMessage("Loading all data (500 records)...")
            self.refresh_all_tables()

    def apply_today_filter(self):
        if not hasattr(self, 'today_filter_enabled') or not self.today_filter_enabled:
            return
        
        for table_name in self.table_widgets.keys():
            self.pending_refreshes.add(table_name)
            self.db_worker.add_task('today_data', table_name=table_name, limit=1000)
    
    def _create_table_widget(self, title):
        try:
            table = QTableWidget()
            table.setObjectName(f"{title.replace(' ', '_')}_table")
            table.setSelectionBehavior(QTableWidget.SelectRows)
            table.setSelectionMode(QTableWidget.MultiSelection)
            table.setEditTriggers(QTableWidget.NoEditTriggers)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            table.verticalHeader().setVisible(False)
            table.setAlternatingRowColors(True)
            table.setSortingEnabled(True)
            table.setContextMenuPolicy(Qt.CustomContextMenu)
            table.customContextMenuRequested.connect(lambda pos, t=title: self._show_context_menu(pos, t))
            
            table.title = title
            
            return table
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to create {title} table: {str(e)}")
            raise
            
    def _create_table_group(self, title, table_widget):
        group = QGroupBox(title)
        layout = QVBoxLayout(group)
        
        layout.addWidget(table_widget)
        
        button_layout = QHBoxLayout()
        
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(lambda: self.refresh_table(title))
        
        filter_btn = QPushButton("Filter")
        filter_btn.clicked.connect(lambda checked, name=title: self.show_filter_dialog(name))
        
        edit_btn = QPushButton("Edit")
        edit_btn.clicked.connect(lambda: self.edit_selected_row(title))
        
        delete_btn = QPushButton("Delete")
        delete_btn.clicked.connect(lambda: self.delete_selected_row(title))
        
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
        menu = QMenu()
        
        refresh_action = menu.addAction("Refresh")
        filter_action = menu.addAction("Filter")
        menu.addSeparator()
        edit_action = menu.addAction("Edit")
        delete_action = menu.addAction("Delete")
        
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
        """Refresh all tables - non-blocking"""
        self.statusBar().showMessage("Refreshing all tables...")
        
        for table_name in self.table_widgets.keys():
            self.refresh_table(table_name)
    
    def refresh_table(self, table_name, limit=None):
        """Refresh a single table - non-blocking"""
        if limit is None:
            limit = 1000 if self.today_filter_enabled else 500
            
        self.pending_refreshes.add(table_name)
        self.db_worker.add_task('load_data', 
                              table_name=table_name, 
                              limit=limit, 
                              today_filter=self.today_filter_enabled)
    
    def apply_filters(self, filters=None, table_name=None):
        """Apply filters - non-blocking"""
        target_table_name = table_name or self.current_table_name
        
        if not target_table_name:
            return
        
        if filters is not None:
            self.table_filters[target_table_name] = filters
        
        # If no filters, just refresh
        if not filters.get('search_text') and not filters.get('filters'):
            self.refresh_table(target_table_name)
            return
        
        self.pending_refreshes.add(target_table_name)
        self.db_worker.add_task('apply_filters',
                              table_name=target_table_name,
                              filters=filters,
                              limit=1000 if self.today_filter_enabled else 500,
                              today_filter=self.today_filter_enabled)
    
    def _row_data_matches(self, row1, row2):
        key_fields = ['id', 'vin', 'barcode', 'serial_number']
        
        for key in key_fields:
            if key in row1 and key in row2:
                if row1[key] and row2[key] and row1[key] == row2[key]:
                    return True
        
        return row1 == row2
    
    def move_to_reprint(self):
        table, table_name = self.get_current_table()
        if not table or not table_name:
            QMessageBox.warning(self, "No Table Selected", "Please select a table first.")
            return
            
        if table_name == "Reprint":
            QMessageBox.information(self, "Invalid Operation", "Cannot move rows from Reprint table to itself.")
            return
            
        self.move_selected_to_reprint(table_name)
    
    def move_selected_to_reprint(self, source_table_name):
        try:
            source_table = self.table_widgets[source_table_name]
            selected_items = source_table.selectedItems()
            
            if not selected_items:
                QMessageBox.warning(self, "No Selection", f"Please select rows from {source_table_name} to move to Reprint.")
                return
            
            selected_rows = set()
            for item in selected_items:
                selected_rows.add(item.row())
            
            source_headers = []
            for col in range(source_table.columnCount()):
                header = source_table.horizontalHeaderItem(col).text()
                source_headers.append(header)
            
            selected_data = []
            for row in selected_rows:
                row_data = {}
                for col, header in enumerate(source_headers):
                    item = source_table.item(row, col)
                    row_data[header] = item.text() if item else ""
                selected_data.append(row_data)
            
            reply = QMessageBox.question(
                self,
                "Confirm Move to Reprint",
                f"Are you sure you want to move {len(selected_rows)} selected row(s) from {source_table_name} to Reprint table?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            
            if reply != QMessageBox.Yes:
                return
            
            self.db_worker.add_task('move_to_reprint',
                                  source_table_name=source_table_name,
                                  selected_data=selected_data,
                                  source_headers=source_headers)
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to move rows to Reprint: {str(e)}")
    
    def clear_reprint_table(self):
        try:
            reply = QMessageBox.question(
                self,
                "Confirm Clear Reprint Table",
                "Are you sure you want to clear all data from the Reprint table?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                self.db_worker.add_task('clear_reprint')
                
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to clear Reprint table: {str(e)}")
    
    def toggle_auto_refresh(self):
        if self.refresh_timer.isActive():
            self.refresh_timer.stop()
            self.auto_refresh_action.setText("Auto-refresh (Off)")
        else:
            self.refresh_timer.start(self.refresh_interval)
            self.auto_refresh_action.setText(f"Auto-refresh ({self.refresh_interval//1000}s)")
        self.auto_refresh_action.setChecked(self.refresh_timer.isActive())
    
    def show_filter_dialog(self, table_name=None):
        try:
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

            self.current_table_name = table_name

            columns = []
            for col in range(table.columnCount()):
                header = table.horizontalHeaderItem(col)
                if header and header.text().strip():
                    columns.append(header.text())

            if not columns:
                QMessageBox.warning(self, "Error", 
                                 "No valid column headers found in the table.")
                return

            dialog = FilterDialog(self, columns, table_name)
            
            current_filters = self.table_filters.get(table_name, 
                                                  {"search_text": "", "filters": []})
            
            dialog.search_edit.setText(current_filters.get("search_text", ""))
            
            while dialog.filters_layout.count() > 1:
                item = dialog.filters_layout.takeAt(1)
                if item.widget():
                    item.widget().deleteLater()
            
            for f in current_filters.get("filters", []):
                if isinstance(f, dict):
                    dialog.add_filter_row(
                        f.get("column", columns[0] if columns else ""),
                        f.get("operator", "contains"),
                        f.get("value", "")
                    )
            
            if dialog.exec_() == QDialog.Accepted:
                search_text = dialog.search_edit.text().strip()
                filters = dialog.get_filters()
                
                self.table_filters[table_name] = {
                    "search_text": search_text,
                    "filters": filters
                }
                
                self.apply_filters(filters, table_name)
                
        except Exception as e:
            QMessageBox.critical(self, "Error", 
                               f"Failed to show filter dialog: {str(e)}")
            print(f"Error in show_filter_dialog: {str(e)}")
    
    def get_current_table(self):
        for name, widget in self.table_widgets.items():
            if widget.hasFocus() or widget.selectedItems():
                return widget, name
        
        from PyQt5.QtGui import QCursor
        cursor_pos = self.mapFromGlobal(QCursor.pos())
        for name, widget in self.table_widgets.items():
            if widget.geometry().contains(cursor_pos):
                return widget, name
        
        if self.table_widgets:
            first_name = list(self.table_widgets.keys())[0]
            return self.table_widgets[first_name], first_name
            
        return None, None
        
    def edit_selected_row(self, table_name=None):
        if table_name is None:
            table, table_name = self.get_current_table()
        else:
            table = self.table_widgets.get(table_name)
            
        selected_items = table.selectedItems()
        
        if not selected_items:
            QMessageBox.information(self, "No Selection", "Please select a row to edit.")
            return
            
        row = selected_items[0].row()
        
        row_data = {}
        for col in range(table.columnCount()):
            header = table.horizontalHeaderItem(col).text()
            cell = table.item(row, col)
            row_data[header] = cell.text() if cell else ""
        
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Edit {table_name} - ID: {row_data.get('id', 'N/A')}")
        dialog.setMinimumWidth(600)
        
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        
        form_widget = QWidget()
        layout = QFormLayout(form_widget)
        
        edit_widgets = {}
        for header, value in row_data.items():
            if header.lower() == 'id':
                continue
                
            label = QLabel(header)
            
            if any(term in header.lower() for term in ['date', 'time', 'timestamp']):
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
                    
                    calendar.selectionChanged.connect(on_date_selected)
                    
                    btn_ok = QPushButton("OK")
                    btn_ok.clicked.connect(on_date_selected)
                    
                    layout = QVBoxLayout()
                    layout.addWidget(calendar)
                    layout.addWidget(btn_ok)
                    
                    dialog_cal = QDialog()
                    dialog_cal.setLayout(layout)
                    dialog_cal.setWindowTitle("Select Date")
                    
                    btn_pos = btn_calendar.mapToGlobal(btn_calendar.rect().bottomLeft())
                    dialog_cal.setGeometry(btn_pos.x(), btn_pos.y(), 350, 300)
                    dialog_cal.exec_()
                
                btn_calendar.clicked.connect(lambda checked, e=line_edit: show_calendar(e))
                
                hbox.addWidget(line_edit)
                hbox.addWidget(btn_calendar)
                
                edit_widgets[header] = line_edit
                layout.addRow(label, widget)
            else:
                line_edit = QLineEdit(value)
                edit_widgets[header] = line_edit
                layout.addRow(label, line_edit)
        
        scroll.setWidget(form_widget)
        
        main_layout = QVBoxLayout(dialog)
        main_layout.addWidget(scroll)
        
        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)
        main_layout.addWidget(button_box)
        
        screen = QApplication.primaryScreen().geometry()
        dialog.setGeometry(
            (screen.width() - 650) // 2,
            (screen.height() - 600) // 2,
            650,
            min(600, screen.height() - 100)
        )
        
        if dialog.exec_() == QDialog.Accepted:
            self.db_worker.add_task('update_record',
                                  table_name=table_name,
                                  row_data=row_data,
                                  edit_widgets=edit_widgets)
    
    def delete_selected_row(self, table_name=None):
        if table_name is None:
            _, table_name = self.get_current_table()
            
        table = self.table_widgets.get(table_name)
        if not table:
            QMessageBox.warning(self, "Error", f"Table '{table_name}' not found.")
            return
            
        selected_items = table.selectedItems()
        
        if not selected_items:
            QMessageBox.warning(self, "No Selection", "Please select a row to delete.")
            return
            
        row = selected_items[0].row()
        
        item_id = table.item(row, 0).text()
        
        reply = QMessageBox.question(
            self, 
            "Confirm Deletion", 
            f"Are you sure you want to delete this record from {table_name}?\nID: {item_id}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.db_worker.add_task('delete_record',
                                  table_name=table_name,
                                  item_id=item_id)
    
    def closeEvent(self, event):
        if hasattr(self, 'refresh_timer') and self.refresh_timer.isActive():
            self.refresh_timer.stop()
        
        if hasattr(self, 'db_worker'):
            self.db_worker.stop()
        
        event.accept()


def main():
    app = QApplication(sys.argv)
    
    app.setStyle('Fusion')
    
    window = TableMonitorApp()
    window.show()
    
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()