from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTextEdit, QFileDialog, QMessageBox, QGroupBox
from PyQt5.QtCore import Qt

class LogTabUIQt(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.logs = []
        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        # Controls
        controls_group = QGroupBox("Log Controls")
        controls_layout = QHBoxLayout(controls_group)
        self.clear_btn = QPushButton("Clear Log")
        self.clear_btn.clicked.connect(self.clear_log)
        controls_layout.addWidget(self.clear_btn)
        self.export_btn = QPushButton("Export Log")
        self.export_btn.clicked.connect(self.export_log)
        controls_layout.addWidget(self.export_btn)
        main_layout.addWidget(controls_group)

        # Log area
        self.text_area = QTextEdit()
        self.text_area.setReadOnly(True)
        main_layout.addWidget(self.text_area)

    def append_log(self, message):
        self.logs.append(message)
        self.text_area.append(message)

    def clear_log(self):
        self.logs.clear()
        self.text_area.clear()

    def export_log(self):
        if not self.logs:
            QMessageBox.warning(self, "No Log", "No log messages to export.")
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Export Log", "", "Text Files (*.txt);;All Files (*)")
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write('\n'.join(self.logs))
                QMessageBox.information(self, "Export Success", f"Log exported to {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Export Error", f"Failed to export log: {e}") 