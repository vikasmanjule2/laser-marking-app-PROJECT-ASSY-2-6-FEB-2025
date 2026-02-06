from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton, QGroupBox, QHBoxLayout, QMessageBox
from PyQt5.QtCore import Qt
try:
    import psutil
except ImportError:
    psutil = None

class PerformanceTabUIQt(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()
        self.refresh_stats()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        stats_group = QGroupBox("System Performance")
        stats_layout = QVBoxLayout(stats_group)
        self.cpu_label = QLabel()
        self.mem_label = QLabel()
        stats_layout.addWidget(self.cpu_label)
        stats_layout.addWidget(self.mem_label)
        main_layout.addWidget(stats_group)
        btn_layout = QHBoxLayout()
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh_stats)
        btn_layout.addWidget(self.refresh_btn)
        main_layout.addLayout(btn_layout)

    def refresh_stats(self):
        if psutil:
            cpu = psutil.cpu_percent(interval=0.1)
            mem = psutil.virtual_memory().percent
            self.cpu_label.setText(f"CPU Usage: {cpu}%")
            self.mem_label.setText(f"Memory Usage: {mem}%")
        else:
            self.cpu_label.setText("CPU Usage: [psutil not installed]")
            self.mem_label.setText("Memory Usage: [psutil not installed]") 