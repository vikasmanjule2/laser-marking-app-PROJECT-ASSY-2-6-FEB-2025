import sys
import json
from PyQt5.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QTableWidget, QTableWidgetItem,
    QHeaderView, QFileDialog, QMessageBox, QLabel, QSpinBox, QWidget
)
from PyQt5.QtCore import Qt

JOB_SETTINGS_FILE = 'job_settings.json'

class JobSettingUI(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Job Setting UI')
        self.resize(700, 400)
        self.layout = QVBoxLayout()
        self.setLayout(self.layout)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([
            'Job Number', 'Number of Files', 'Number of Blocks', 'Char Strings per Block'
        ])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.layout.addWidget(self.table)

        btn_layout = QHBoxLayout()
        self.add_btn = QPushButton('Add Job')
        self.remove_btn = QPushButton('Remove Selected Job')
        self.save_btn = QPushButton('Save Jobs')
        self.load_btn = QPushButton('Load Jobs')
        btn_layout.addWidget(self.add_btn)
        btn_layout.addWidget(self.remove_btn)
        btn_layout.addWidget(self.save_btn)
        btn_layout.addWidget(self.load_btn)
        self.layout.addLayout(btn_layout)

        self.add_btn.clicked.connect(self.add_job_row)
        self.remove_btn.clicked.connect(self.remove_selected_job)
        self.save_btn.clicked.connect(self.save_jobs)
        self.load_btn.clicked.connect(self.load_jobs)

        self.load_jobs()

    def add_job_row(self):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for col in range(4):
            item = QTableWidgetItem()
            if col == 0:
                item.setText(str(row + 1))  # Default job number
            else:
                item.setText('1')
            item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, col, item)

    def remove_selected_job(self):
        selected = self.table.currentRow()
        if selected >= 0:
            self.table.removeRow(selected)

    def save_jobs(self):
        jobs = []
        for row in range(self.table.rowCount()):
            try:
                job = {
                    'job_number': int(self.table.item(row, 0).text()),
                    'num_files': int(self.table.item(row, 1).text()),
                    'num_blocks': int(self.table.item(row, 2).text()),
                    'char_strings_per_block': int(self.table.item(row, 3).text()),
                }
                jobs.append(job)
            except Exception as e:
                QMessageBox.warning(self, 'Error', f'Invalid data in row {row+1}: {e}')
                return
        with open(JOB_SETTINGS_FILE, 'w') as f:
            json.dump(jobs, f, indent=2)
        QMessageBox.information(self, 'Saved', 'Job settings saved!')

    def load_jobs(self):
        self.table.setRowCount(0)
        try:
            with open(JOB_SETTINGS_FILE, 'r') as f:
                jobs = json.load(f)
            for job in jobs:
                row = self.table.rowCount()
                self.table.insertRow(row)
                self.table.setItem(row, 0, QTableWidgetItem(str(job.get('job_number', ''))))
                self.table.setItem(row, 1, QTableWidgetItem(str(job.get('num_files', ''))))
                self.table.setItem(row, 2, QTableWidgetItem(str(job.get('num_blocks', ''))))
                self.table.setItem(row, 3, QTableWidgetItem(str(job.get('char_strings_per_block', ''))))
        except Exception:
            pass  # No file or invalid file, start empty

if __name__ == '__main__':
    app = QApplication(sys.argv)
    dlg = JobSettingUI()
    dlg.show()
    sys.exit(app.exec_()) 