from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QFileDialog, QTextEdit, QGroupBox, QMessageBox)
from PyQt5.QtCore import Qt
import json
import pyodbc

SETTINGS_FILE = 'settings.json'
MES_TABLE = 'mes_data'

def get_sqlserver_conn_str():
    with open(SETTINGS_FILE, 'r') as f:
        settings = json.load(f)
    db = settings['database']
    return (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={db['server']};DATABASE={db['name']};UID={db['username']};PWD={db['password']}"
    )

def ensure_mes_table_exists():
    conn_str = get_sqlserver_conn_str()
    conn = pyodbc.connect(conn_str, autocommit=True)
    c = conn.cursor()
    columns = [
        'header', 'timestamp', 'device_id', 'data_length', 'blanks', 'new_data_flag', 'last_seq', 'status',
        'trim_seq', 'body_number', 'model_name', 'trim_level', 'id_approval_no', 'vin', 'domestic_code',
        'prod_year', 'const1', 'prod_mm', 'tm_remove_spec_req', 'space1', 'ext_color', 'int_color',
        'bdytype', 'engine_no', 'rsv2', 'total_weight', 'max_traction_weight', 'frt_axle_weight',
        'rr_axle_weight', 'space2', 'idtype_region', 'p_c', 'prod_mm_yy', 'space3', 'trim_line', 'prod_mm_yy2'
    ]
    columns_sql = ',\n'.join([f'[{col}] NVARCHAR(MAX)' for col in columns])
    c.execute(f'''
        IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='{MES_TABLE}' and xtype='U')
        CREATE TABLE {MES_TABLE} (
            id INT IDENTITY(1,1) PRIMARY KEY,\n{columns_sql},\nreceived_at DATETIME DEFAULT GETDATE()
        )''')
    conn.close()

class MESDataViewerTabUIQt(QWidget):
    def __init__(self, mes_client, parent=None):
        super().__init__(parent)
        self.mes_client = mes_client
        self.mes_data = []
        ensure_mes_table_exists()  # Ensure table exists before UI init
        self.init_ui()

    def get_columns(self):
        # Get column names from the SQL Server table
        conn_str = get_sqlserver_conn_str()
        conn = pyodbc.connect(conn_str, autocommit=True)
        c = conn.cursor()
        c.execute(f"SELECT TOP 1 * FROM {MES_TABLE}")
        columns = [column[0] for column in c.description if column[0] != 'id']
        conn.close()
        return columns

    def init_ui(self):
        try:
           main_layout = QVBoxLayout(self)
           # Controls
           controls_group = QGroupBox("MES Data Controls")
           controls_layout = QHBoxLayout(controls_group)
           self.refresh_btn = QPushButton("Refresh")
           self.refresh_btn.clicked.connect(self.load_data)
           controls_layout.addWidget(self.refresh_btn)
           self.export_btn = QPushButton("Export to CSV")
           self.export_btn.clicked.connect(self.export_csv)
           controls_layout.addWidget(self.export_btn)
           main_layout.addWidget(controls_group)

           self.columns = self.get_columns()
           self.table = QTableWidget(0, len(self.columns))
           self.table.setHorizontalHeaderLabels(self.columns)
           self.table.horizontalHeader().setStretchLastSection(True)
           self.table.itemSelectionChanged.connect(self.show_details)
           main_layout.addWidget(self.table)

           details_group = QGroupBox("Record Details")
           details_layout = QVBoxLayout(details_group)
           self.details_text = QTextEdit()
           self.details_text.setReadOnly(True)
           details_layout.addWidget(self.details_text)
           main_layout.addWidget(details_group)
        except Exception as e:   
           print(f"intit error in MES data viewer tab{e}")
           pass

    def load_data(self):
        try:
            conn_str = get_sqlserver_conn_str()
            conn = pyodbc.connect(conn_str, autocommit=True)
            c = conn.cursor()
            c.execute(f'SELECT {", ".join(self.columns)} FROM {MES_TABLE} ORDER BY id DESC')
            rows = c.fetchall()
            conn.close()
            self.table.setRowCount(0)
            for i, row in enumerate(rows):
                self.table.insertRow(i)
                for j, value in enumerate(row):
                    self.table.setItem(i, j, QTableWidgetItem(str(value)))
            self.mes_data = [dict(zip(self.columns, row)) for row in rows]
        except Exception as e:   
           print(f"intit error in MES data viewer tab load data {e}")  
           pass      

    def export_csv(self):

        if not self.mes_data:
            QMessageBox.warning(self, "No Data", "No MES data to export.")
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Export to CSV", "", "CSV Files (*.csv);;All Files (*)")
        if filename:
            try:
                import csv
                with open(filename, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=self.columns)
                    writer.writeheader()
                    writer.writerows(self.mes_data)
                QMessageBox.information(self, "Export Success", f"MES data exported to {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Export Error", f"Failed to export data: {e}")

    def populate_table(self):
        try:
           self.load_data()
        except Exception as e:   
           print(f"intit error in MES data viewer tab populate_table  { e}")  
           pass
    def show_details(self):
        try:
           selected = self.table.selectedItems()
           if not selected:
               self.details_text.clear()
               return
           row = selected[0].row()
           record = self.mes_data[row] if row < len(self.mes_data) else {}
           details = json.dumps(record, indent=2)
           self.details_text.setPlainText(details) 
        except Exception as e:   
           print(f"intit error in MES data viewer tab populate_table  { e}")  
           pass