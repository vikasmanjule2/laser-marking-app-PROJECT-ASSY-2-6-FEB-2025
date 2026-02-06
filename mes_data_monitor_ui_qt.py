from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QGroupBox, QTextEdit, QTableWidget, QTableWidgetItem, QHeaderView, QLineEdit, QFileDialog, QMessageBox
)
from PyQt5.QtCore import Qt, QTimer, QDateTime
from mes_client_qt import MESClientQt

class MESDataMonitorUIQt(QWidget):
    def __init__(self, mes_client, parent=None):
        super().__init__(parent)
        self.mes_client = mes_client
        self.mes_processor = None # Assuming mes_processor is not passed in __init__
        self.mes_history = []
        self.is_monitoring = False
        self.init_ui()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.auto_refresh)

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        # Title
        title = QLabel("MES Data Monitor")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 18pt; font-weight: bold;")
        main_layout.addWidget(title)

        # Control Panel
        control_group = QGroupBox("Control Panel")
        control_layout = QHBoxLayout(control_group)
        self.monitor_btn = QPushButton("Start Monitoring")
        self.monitor_btn.clicked.connect(self.toggle_monitoring)
        control_layout.addWidget(self.monitor_btn)
        self.refresh_btn = QPushButton("Refresh Now")
        self.refresh_btn.clicked.connect(self.refresh_data)
        control_layout.addWidget(self.refresh_btn)
        self.clear_btn = QPushButton("Clear History")
        self.clear_btn.clicked.connect(self.clear_history)
        control_layout.addWidget(self.clear_btn)
        self.export_btn = QPushButton("Export Data")
        self.export_btn.clicked.connect(self.export_data)
        control_layout.addWidget(self.export_btn)
        self.status_label = QLabel("Status: Stopped")
        control_layout.addWidget(self.status_label)
        main_layout.addWidget(control_group)

        # Current MES Data
        current_group = QGroupBox("Current MES Data")
        current_layout = QHBoxLayout(current_group)
        # Raw Data
        raw_layout = QVBoxLayout()
        raw_layout.addWidget(QLabel("Raw MES Data:"))
        self.raw_data_text = QTextEdit()
        self.raw_data_text.setReadOnly(True)
        raw_layout.addWidget(self.raw_data_text)
        current_layout.addLayout(raw_layout)
        # Processed Data
        processed_layout = QVBoxLayout()
        processed_layout.addWidget(QLabel("Processed MES Data:"))
        self.processed_data_text = QTextEdit()
        self.processed_data_text.setReadOnly(True)
        processed_layout.addWidget(self.processed_data_text)
        current_layout.addLayout(processed_layout)
        main_layout.addWidget(current_group)

        # Statistics
        stats_group = QGroupBox("Statistics")
        stats_layout = QHBoxLayout(stats_group)
        self.total_records_label = QLabel("Total Records: 0")
        stats_layout.addWidget(self.total_records_label)
        self.last_update_label = QLabel("Last Update: Never")
        stats_layout.addWidget(self.last_update_label)
        self.connection_label = QLabel("Connection: Unknown")
        stats_layout.addWidget(self.connection_label)
        main_layout.addWidget(stats_group)

        # MES Data History
        history_group = QGroupBox("MES Data History")
        history_layout = QVBoxLayout(history_group)
        self.history_table = QTableWidget(0, 5)
        self.history_table.setHorizontalHeaderLabels(["Timestamp", "Raw Data", "Processed Data", "Status", "Processing Time"])
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        history_layout.addWidget(self.history_table)
        main_layout.addWidget(history_group)

        # Test Processing
        test_group = QGroupBox("Test MES Processing")
        test_layout = QVBoxLayout(test_group)
        input_layout = QHBoxLayout()
        input_layout.addWidget(QLabel("Test Data:"))
        self.test_data_input = QLineEdit()
        self.test_data_input.setPlaceholderText("MES:  ABC123  ,STATUS:OK,DATE:2024-01-01")
        input_layout.addWidget(self.test_data_input)
        self.test_btn = QPushButton("Test Processing")
        self.test_btn.clicked.connect(self.test_processing)
        input_layout.addWidget(self.test_btn)
        test_layout.addLayout(input_layout)
        self.test_results_text = QTextEdit()
        self.test_results_text.setReadOnly(True)
        test_layout.addWidget(QLabel("Test Results:"))
        test_layout.addWidget(self.test_results_text)
        main_layout.addWidget(test_group)

    def toggle_monitoring(self):
        if self.is_monitoring:
            self.is_monitoring = False
            self.monitor_btn.setText("Start Monitoring")
            self.status_label.setText("Status: Stopped")
            self.timer.stop()
            if self.mes_client:
                self.mes_client.stop()
        else:
            self.is_monitoring = True
            self.monitor_btn.setText("Stop Monitoring")
            self.status_label.setText("Status: Monitoring")
            if self.mes_client:
                self.mes_client.start()
            self.timer.start(2000)  # Auto-refresh every 2 seconds

    def auto_refresh(self):
        if self.is_monitoring:
            self.refresh_data()

    def refresh_data(self):
        # Use MESClientQt to fetch real data
        if self.mes_client:
            data = self.mes_client.get_latest_data()
            if data:
                raw, processed, status, timestamp = data
                self.update_mes_data(raw, processed, status, "1ms")
            else:
                now = QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss")
                self.update_mes_data("No data", "", "NO DATA", "0ms")
        else:
            now = QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss")
            self.update_mes_data("No MES client", "", "ERR MAIN", "0ms")

    def update_mes_data(self, raw_data, processed_data, status, processing_time):
        now = QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss")
        self.raw_data_text.setPlainText(f"[{now}] {raw_data}")
        self.processed_data_text.setPlainText(f"[{now}] {processed_data}")
        row = [now, raw_data, processed_data, status, processing_time]
        self.mes_history.insert(0, row)
        self.history_table.insertRow(0)
        for col, value in enumerate(row):
            self.history_table.setItem(0, col, QTableWidgetItem(str(value)))
        self.total_records_label.setText(f"Total Records: {len(self.mes_history)}")
        self.last_update_label.setText(f"Last Update: {now}")
        self.connection_label.setText("Connection: OK")
        # Limit history to last 1000 entries
        if self.history_table.rowCount() > 1000:
            self.history_table.removeRow(self.history_table.rowCount() - 1)
            self.mes_history = self.mes_history[:1000]

    def clear_history(self):
        self.mes_history.clear()
        self.history_table.setRowCount(0)
        self.total_records_label.setText("Total Records: 0")

    def export_data(self):
        if not self.mes_history:
            QMessageBox.warning(self, "No Data", "No MES data to export.")
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Export Data", "", "CSV Files (*.csv);;All Files (*)")
        if filename:
            try:
                import csv
                with open(filename, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow(["Timestamp", "Raw Data", "Processed Data", "Status", "Processing Time"])
                    writer.writerows(self.mes_history)
                QMessageBox.information(self, "Export Success", f"MES data exported to {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Export Error", f"Failed to export data: {e}")

    def test_processing(self):
        test_data = self.test_data_input.text()
        if not test_data:
            QMessageBox.warning(self, "No Test Data", "Please enter test data.")
            return
        # Stub: Replace with real processing logic
        result = f"Original: {test_data}\nFinal: {test_data[::-1]}\nProcessing Steps:\n- Reverse string"
        self.test_results_text.setPlainText(result) 