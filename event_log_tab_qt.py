from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QTableWidget, QTableWidgetItem, QHeaderView, QLineEdit, QLabel, QSpinBox, QCheckBox, QMessageBox
from PyQt5.QtCore import Qt
import pyodbc
from mes_data_viewer_tab_qt import get_sqlserver_conn_str
from event_logger import set_duplicate_threshold, clear_log_cache


class EventLogTabUIQt(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_ui()
        self.load_data()

    def _init_ui(self):
        layout = QVBoxLayout(self)

        # Top controls row
        controls = QHBoxLayout()
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search message...")
        controls.addWidget(QLabel("Filter:"))
        controls.addWidget(self.search_box)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.load_data)
        controls.addWidget(self.refresh_btn)
        layout.addLayout(controls)

        # Optimization controls row
        opt_controls = QHBoxLayout()
        opt_controls.addWidget(QLabel("Duplicate Prevention:"))
        
        self.threshold_spinbox = QSpinBox()
        self.threshold_spinbox.setRange(1, 60)
        self.threshold_spinbox.setValue(2)
        self.threshold_spinbox.setSuffix(" sec")
        self.threshold_spinbox.valueChanged.connect(self._update_threshold)
        opt_controls.addWidget(QLabel("Threshold:"))
        opt_controls.addWidget(self.threshold_spinbox)
        
        self.clear_cache_btn = QPushButton("Clear Cache")
        self.clear_cache_btn.clicked.connect(self._clear_cache)
        opt_controls.addWidget(self.clear_cache_btn)
        
        self.cleanup_btn = QPushButton("Clean Duplicates")
        self.cleanup_btn.clicked.connect(self._cleanup_duplicates)
        opt_controls.addWidget(self.cleanup_btn)
        
        opt_controls.addStretch()
        layout.addLayout(opt_controls)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Time", "Source", "Type", "Message", "Details"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(4,QHeaderView.Stretch)
        self.table.setWordWrap(True)
        
        self.table.setColumnWidth(0,80)
        self.table.setColumnWidth(1,80)
        self.table.setColumnWidth(2,80)
        self.table.setColumnWidth(3,80)
        self.table.setColumnWidth(4,1000)
        self.table.verticalHeader().setDefaultSectionSize(80)
        self.table.setTextElideMode(Qt.ElideNone)
        self.table.resizeRowsToContents()
        
        layout.addWidget(self.table)

        self.search_box.textChanged.connect(self._apply_filter)

    def _fetch(self):
        conn_str = get_sqlserver_conn_str()
        with pyodbc.connect(conn_str, autocommit=True) as conn:
            c = conn.cursor()
            c.execute(
                """
                SELECT TOP 500
                    CONVERT(varchar(19), event_time, 120) AS event_time,
                    source, event_type, message, details
                FROM event_log
                ORDER BY id DESC
                """
            )
            rows = c.fetchall()
        return rows

    def load_data(self):
        try:
            rows = self._fetch()
        except Exception:
            rows = []
        self._rows = rows
        self._render(rows)

    def _render(self, rows):
        self.table.setRowCount(0)
        for i, r in enumerate(rows):
            self.table.insertRow(i)
            for j, value in enumerate(r):
                self.table.setItem(i, j, QTableWidgetItem("" if value is None else str(value)))

    def _apply_filter(self, text):
        text = (text or "").strip().lower()
        if not text:
            self._render(self._rows)
            return
        filtered = [r for r in self._rows if any((str(col).lower().find(text) >= 0) for col in r)]
        self._render(filtered)

    def _update_threshold(self, value):
        """Update the duplicate prevention threshold"""
        try:
            set_duplicate_threshold(value)
            QMessageBox.information(self, "Threshold Updated", f"Duplicate prevention threshold set to {value} seconds")
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to update threshold: {e}")

    def _clear_cache(self):
        """Clear the event log cache"""
        try:
            clear_log_cache()
            QMessageBox.information(self, "Cache Cleared", "Event log cache has been cleared")
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to clear cache: {e}")

    def _cleanup_duplicates(self):
        """Remove duplicate entries from the database"""
        try:
            conn_str = get_sqlserver_conn_str()
            with pyodbc.connect(conn_str, autocommit=True) as conn:
                c = conn.cursor()
                # Remove duplicates based on source, event_type, message within 2 seconds
                c.execute("""
                    WITH DuplicateCTE AS (
                        SELECT id, 
                               ROW_NUMBER() OVER (
                                   PARTITION BY source, event_type, message, 
                                   DATEPART(year, event_time), DATEPART(month, event_time), 
                                   DATEPART(day, event_time), DATEPART(hour, event_time), 
                                   DATEPART(minute, event_time), DATEPART(second, event_time)/2
                                   ORDER BY event_time DESC
                               ) as rn
                        FROM event_log
                    )
                    DELETE FROM event_log 
                    WHERE id IN (SELECT id FROM DuplicateCTE WHERE rn > 1)
                """)
                rows_affected = c.rowcount
            
            QMessageBox.information(self, "Cleanup Complete", f"Removed {rows_affected} duplicate entries")
            self.load_data()  # Refresh the display
            
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to cleanup duplicates: {e}")


