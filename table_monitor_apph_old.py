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
                            QSizePolicy, QSpacerItem, QFrame, QScrollArea, QSplitter)
from PyQt5.QtCore import Qt, QTimer, QDateTime, QDate, QTime, QSize, QEvent, QObject, QPoint, pyqtSignal, QRect, QSettings
from PyQt5.QtGui import QIcon, QColor, QFont, QPixmap, QPainter, QPen, QBrush, QLinearGradient, QPalette, QTextCursor, QTextCharFormat, QTextFormat, QSyntaxHighlighter, QTextDocument, QTextDocumentFragment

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

class FilterDialog(QDialog):
    def __init__(self, parent=None, columns=None):
        super().__init__(parent)
        self.columns = columns or []
        self.filters = {}
        self.setWindowTitle("Filter Data")
        self.setMinimumWidth(600)
        self.init_ui()
    
    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # Search box for all columns
        search_layout = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search in all columns...")
        self.search_edit.textChanged.connect(self.on_search_changed)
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
        button_box.button(QDialogButtonBox.Apply).clicked.connect(self.apply_filters)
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
        for text, data in operators:
            operator_combo.addItem(text, data)
        if operator:
            idx = operator_combo.findData(operator)
            if idx >= 0:
                operator_combo.setCurrentIndex(idx)
        
        # Value input
        value_edit = QLineEdit(value)
        
        # Remove button
        remove_btn = QPushButton("✕")
        remove_btn.setMaximumWidth(30)
        remove_btn.clicked.connect(lambda: self.remove_filter_row(row))
        
        # Add widgets to row
        row_layout.addWidget(column_combo, 2)
        row_layout.addWidget(operator_combo, 1)
        row_layout.addWidget(value_edit, 2)
        row_layout.addWidget(remove_btn)
        
        # Add row to layout
        self.filters_layout.addWidget(row)
        
        # Store references
        row.column_combo = column_combo
        row.operator_combo = operator_combo
        row.value_edit = value_edit
        
        return row
    
    def remove_filter_row(self, row):
        # Only remove if there's more than one row
        if self.filters_layout.count() > 1:
            self.filters_layout.removeWidget(row)
            row.deleteLater()
    
    def on_search_changed(self, text):
        # Emit signal or store search text
        self.search_text = text
    
    def get_filters(self):
        filters = []
        for i in range(self.filters_layout.count()):
            row = self.filters_layout.itemAt(i).widget()
            if not row:
                continue
                
            column = row.column_combo.currentData()
            operator = row.operator_combo.currentData()
            value = row.value_edit.text()
            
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
    
    def apply_filters(self):
        self.filters = self.get_filters()
        # Emit signal or call parent method to apply filters
        if hasattr(self.parent(), 'apply_filters'):
            self.parent().apply_filters(self.filters)
    
    def reset_filters(self):
        # Clear all filter rows
        while self.filters_layout.count() > 1:  # Keep at least one row
            row = self.filters_layout.itemAt(0).widget()
            self.filters_layout.removeWidget(row)
            row.deleteLater()
        
        # Reset the first row
        first_row = self.filters_layout.itemAt(0).widget()
        first_row.column_combo.setCurrentIndex(0)
        first_row.operator_combo.setCurrentIndex(0)
        first_row.value_edit.clear()
        
        # Clear search
        self.search_edit.clear()
        
        # Reset filters
        self.filters = {}
        
        # Apply empty filters to reset the view
        self.apply_filters()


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
            
            # Create tab widget for tables
            self.tab_widget = QTabWidget()
            
            # Create tabs for each table with empty column lists - will be populated dynamically
            self.mes_tab = self._create_table_tab("MES Data", [])
            self.vin_processed_tab = self._create_table_tab("VIN Processed", [])
            self.reprint_tab = self._create_table_tab("Reprint", [])
            self.final_processed_tab = self._create_table_tab("Final Processed", [])
            
            # Add tabs to tab widget
            self.tab_widget.addTab(self.mes_tab, "MES Data")
            self.tab_widget.addTab(self.vin_processed_tab, "VIN Processed")
            self.tab_widget.addTab(self.reprint_tab, "Reprint")
            self.tab_widget.addTab(self.final_processed_tab, "Final Processed")
            
            # Create latest records panel
            latest_records_panel = self._create_latest_records_panel()
            
            # Add widgets to main layout
            main_layout.addWidget(latest_records_panel)
            main_layout.addWidget(self.tab_widget)
            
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
        
    
    def _create_table_tab(self, title, headers):
        """Create a tab with a table and action buttons"""
        # Create tab widget
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        # Create table
        table = QTableWidget()
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QTableWidget.SingleSelection)
        
        # Store table reference
        setattr(self, f"{title.lower().replace(' ', '_')}_table", table)
        
        # Create button panel
        button_panel = QHBoxLayout()
        
        # Add action buttons
        btn_refresh = QPushButton("Refresh")
        btn_refresh.clicked.connect(lambda: self.refresh_table(title))
        
        btn_edit = QPushButton("Edit")
        btn_edit.clicked.connect(lambda: self.edit_selected_row(title))
        
        btn_delete = QPushButton("Delete")
        btn_delete.clicked.connect(lambda: self.delete_selected_row(title))
        
        btn_reprint = QPushButton("Reprint/Remark")
        btn_reprint.clicked.connect(lambda: self.reprint_remark(title))
        
# Table-specific buttons can be added here
        
        # Add buttons to panel
        button_panel.addWidget(btn_refresh)
        button_panel.addWidget(btn_edit)
        button_panel.addWidget(btn_delete)
        button_panel.addWidget(btn_reprint)
        button_panel.addStretch()
        
        # Add widgets to layout
        layout.addLayout(button_panel)
        layout.addWidget(table)
        
        return tab
    
    def _create_latest_records_panel(self):
        """Create a panel to display the latest record from each table"""
        panel = QFrame()
        panel.setFrameShape(QFrame.StyledPanel)
        panel.setStyleSheet("background-color: #f0f0f0; padding: 10px;")
        
        layout = QGridLayout(panel)
        
        # Title
        title = QLabel("Latest Records")
        title_font = QFont()
        title_font.setBold(True)
        title_font.setPointSize(12)
        title.setFont(title_font)
        layout.addWidget(title, 0, 0, 1, 2)
        
        # Create sections for each table's latest record
        self.latest_mes_label = QLabel("MES: Loading...")
        self.latest_vin_label = QLabel("VIN Processed: Loading...")
        self.latest_reprint_label = QLabel("Reprint: Loading...")
        self.latest_final_label = QLabel("Final Processed: Loading...")
        
        layout.addWidget(self.latest_mes_label, 1, 0)
        layout.addWidget(self.latest_vin_label, 1, 1)
        layout.addWidget(self.latest_reprint_label, 2, 0)
        layout.addWidget(self.latest_final_label, 2, 1)
        
        # Add refresh button
        btn_refresh = QPushButton("Refresh All")
        btn_refresh.clicked.connect(self.refresh_all_tables)
        layout.addWidget(btn_refresh, 3, 0, 1, 2)
        
        return panel
    
    def refresh_all_tables(self):
        """Refresh all tables and latest records"""
        self.refresh_table("MES Data")
        self.refresh_table("VIN Processed")
        self.refresh_table("Reprint")
        self.refresh_table("Final Processed")
        self.refresh_latest_records()
        self.statusBar().showMessage(f"Last updated: {QDateTime.currentDateTime().toString('yyyy-MM-dd hh:mm:ss')}")
    
    def apply_filters(self, filters=None):
        """Apply filters to the current table"""
        table, table_name = self.get_current_table()
        
        # Update filters if provided
        if filters is not None:
            self.table_filters[table_name] = filters
        else:
            filters = self.table_filters.get(table_name, {"search_text": "", "filters": []})
        
        # Apply filters to the table
        search_text = filters.get('search_text', '').lower()
        column_filters = filters.get('filters', [])
        
        # Show/hide rows based on filters
        for row in range(table.rowCount()):
            should_show = True
            
            # Apply search text filter
            if search_text:
                row_matches = False
                for col in range(table.columnCount()):
                    item = table.item(row, col)
                    if item and search_text in item.text().lower():
                        row_matches = True
                        break
                should_show = row_matches
            
            # Apply column filters
            if should_show and column_filters:
                for f in column_filters:
                    col_name = f.get('column')
                    operator = f.get('operator', 'contains')
                    value = f.get('value', '').lower()
                    
                    # Find column index
                    col_idx = -1
                    for i in range(table.columnCount()):
                        if table.horizontalHeaderItem(i).text() == col_name:
                            col_idx = i
                            break
                    
                    if col_idx == -1:
                        continue
                    
                    # Get cell value
                    item = table.item(row, col_idx)
                    cell_value = item.text().lower() if item else ""
                    
                    # Apply filter
                    if operator == 'contains':
                        if value not in cell_value:
                            should_show = False
                            break
                    elif operator == 'not contains':
                        if value in cell_value:
                            should_show = False
                            break
                    elif operator == '=':
                        if cell_value != value.lower():
                            should_show = False
                            break
                    elif operator == '!=':
                        if cell_value == value.lower():
                            should_show = False
                            break
                    elif operator == '>':
                        try:
                            if float(cell_value or 0) <= float(value or 0):
                                should_show = False
                                break
                        except (ValueError, TypeError):
                            if cell_value.lower() <= value.lower():
                                should_show = False
                                break
                    # Add other operators as needed...
            
            # Show/hide the row
            table.setRowHidden(row, not should_show)
    
    def refresh_table(self, table_name, limit=100):
        """Refresh a specific table"""
        try:
            # Get the table widget
            table = getattr(self, f"{table_name.lower().replace(' ', '_')}_table")
            
            # Save current selection
            selected_rows = [item.row() for item in table.selectedItems()]
            selected_ids = []
            if selected_rows:
                selected_rows = list(set(selected_rows))  # Get unique row numbers
                for row in selected_rows:
                    item = table.item(row, 0)  # Assuming first column has the ID
                    if item:
                        selected_ids.append(item.text())
            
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
                    item = QTableWidgetItem(str(data) if data is not None else "")
                    table.setItem(row_num, col_num, item)
                
                # Restore selection if this row was selected before refresh
                if str(row_data[0]) in selected_ids:  # Assuming first column is ID
                    for col in range(table.columnCount()):
                        table.item(row_num, col).setSelected(True)
            
            # Apply filters after populating
            if table_name in self.table_filters:
                self.apply_filters()
            
            # Update status
            self.statusBar().showMessage(f"{table_name} refreshed with {len(rows)} records")
            
        except Exception as e:
            self.statusBar().showMessage(f"Error refreshing {table_name}: {str(e)}")
    
    def refresh_latest_records(self):
        """Refresh the latest records panel"""
        try:
            cursor = self.conn.cursor()
            
            # Get latest MES record
            cursor.execute("SELECT TOP 1 * FROM mes_data ORDER BY id DESC")
            mes_row = cursor.fetchone()
            if mes_row:
                self.latest_mes_label.setText(f"MES: ID={mes_row[0]}, VIN={mes_row[1] if len(mes_row) > 1 else 'N/A'}")
            
            # Get latest VIN Processed record
            cursor.execute("SELECT TOP 1 * FROM VIN_PROCESSED ORDER BY id DESC")
            vin_row = cursor.fetchone()
            if vin_row:
                self.latest_vin_label.setText(f"VIN Processed: ID={vin_row[0]}, VIN={vin_row[1] if len(vin_row) > 1 else 'N/A'}")
            
            # Get latest Reprint record
            cursor.execute("SELECT TOP 1 * FROM reprint ORDER BY id DESC")
            reprint_row = cursor.fetchone()
            if reprint_row:
                self.latest_reprint_label.setText(f"Reprint: ID={reprint_row[0]}, VIN={reprint_row[1] if len(reprint_row) > 1 else 'N/A'}")
            
            # Get latest Final Processed record
            cursor.execute("SELECT TOP 1 * FROM FINAL_PROCESSED ORDER BY id DESC")
            final_row = cursor.fetchone()
            if final_row:
                self.latest_final_label.setText(f"Final: ID={final_row[0]}, VIN={final_row[1] if len(final_row) > 1 else 'N/A'}")
            
        except Exception as e:
            self.statusBar().showMessage(f"Error refreshing latest records: {str(e)}")
    
    def toggle_auto_refresh(self):
        """Toggle auto-refresh on/off"""
        if self.refresh_timer.isActive():
            self.refresh_timer.stop()
            self.auto_refresh_action.setText("Auto-refresh (Off)")
        else:
            self.refresh_timer.start(self.refresh_interval)
            self.auto_refresh_action.setText(f"Auto-refresh ({self.refresh_interval//1000}s)")
        self.auto_refresh_action.setChecked(self.refresh_timer.isActive())
    
    def show_filter_dialog(self):
        """Show filter dialog for the current table"""
        table, table_name = self.get_current_table()
        
        # Get column names for the filter dialog
        columns = []
        for col in range(table.columnCount()):
            header = table.horizontalHeaderItem(col)
            if header:
                columns.append(header.text())
        
        # Create and show filter dialog
        dialog = FilterDialog(self, columns)
        
        # Load existing filters if any
        if table_name in self.table_filters:
            filters = self.table_filters[table_name]
            dialog.search_edit.setText(filters.get('search_text', ''))
            
            # Clear existing filter rows (except the first one)
            while dialog.filters_layout.count() > 1:
                row = dialog.filters_layout.itemAt(0).widget()
                dialog.filters_layout.removeWidget(row)
                row.deleteLater()
            
            # Add filter rows
            for f in filters.get('filters', []):
                dialog.add_filter_row(
                    f.get('column', ''),
                    f.get('operator', 'contains'),
                    f.get('value', '')
                )
        
        if dialog.exec_() == QDialog.Accepted:
            # Save filters for this table
            self.table_filters[table_name] = dialog.get_filters()
            # Apply filters
            self.apply_filters()
    
    def get_current_table(self):
        """Get the currently active table widget and its name"""
        current_tab_index = self.tab_widget.currentIndex()
        current_tab_name = self.tab_widget.tabText(current_tab_index)
        table_name = current_tab_name
        table = getattr(self, f"{table_name.lower().replace(' ', '_')}_table")
        return table, table_name
        
    def edit_selected_row(self, table_name=None):
        """Edit the selected row in the specified table with improved UI"""
        if table_name is None:
            table, table_name = self.get_current_table()
        else:
            table = getattr(self, f"{table_name.lower().replace(' ', '_')}_table")
            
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
                        date = QDate.fromString(edit_field.text(), "yyyy-MM-dd hh:mm:ss")
                        if date.isValid():
                            calendar.setSelectedDate(date)
                    except:
                        pass
                    
                    def on_date_selected():
                        selected_date = calendar.selectedDate().toString("yyyy-MM-dd")
                        current_time = QTime.currentTime().toString("hh:mm:ss")
                        edit_field.setText(f"{selected_date} {current_time}")
                        calendar.close()
                    
                    calendar.doubleClicked.connect(on_date_selected)
                    
                    # Position the calendar below the button
                    btn_pos = btn_calendar.mapToGlobal(btn_calendar.rect().bottomLeft())
                    calendar.setGeometry(btn_pos.x(), btn_pos.y(), 300, 200)
                    calendar.show()
                
                btn_calendar.clicked.connect(lambda _, e=line_edit: show_calendar(e))
                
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
        table = getattr(self, f"{table_name.lower().replace(' ', '_')}_table")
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
                # In a real implementation, you would delete the record from the database here
                # For example:
                # cursor = self.conn.cursor()
                # cursor.execute(f"DELETE FROM {table_name.replace(' ', '_')} WHERE id = ?", item_id)
                # self.conn.commit()
                
                # Remove the row from the table
                table.removeRow(row)
                self.statusBar().showMessage(f"Record {item_id} deleted from {table_name}")
                
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to delete record: {str(e)}")
    
    def reprint_remark(self, table_name):
        """Handle reprint/remark action for the selected row"""
        table = getattr(self, f"{table_name.lower().replace(' ', '_')}_table")
        selected_rows = table.selectionModel().selectedRows()
        
        if not selected_rows:
            QMessageBox.warning(self, "No Selection", "Please select a row to reprint/remark.")
            return
        
        # In a real implementation, you would handle the reprint/remark logic here
        QMessageBox.information(self, "Reprint/Remark", f"Reprint/Remark dialog for {table_name} would appear here")
    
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
