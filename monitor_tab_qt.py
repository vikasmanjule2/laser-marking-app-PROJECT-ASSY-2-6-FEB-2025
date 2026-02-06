from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel, QHBoxLayout, QFrame, QGridLayout, QSizePolicy
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QPainter, QBrush, QPen

PROCESS_STEPS = [
    "MES Data Loaded",
    "Marking",
    "Verification",
    "Cutting",
    "Bin/Tray"
]

INTERLOCKS = [
    ("TESA TAPE DETECTION SENSOR", 36),
    ("CUTTER COVER SENSOR", 38),
    ("HOME POSITION", 18),
    ("LASER CONTROLLER ERROR", 43),
    ("FUME EXTRACTOR READY", 45),
    ("CONTROLLER AC FEEDBACK", 1),
    ("LASER HEAD AC FEEDBACK", 2),
    ("MODULAR IO POWER 24VDC", 10),
    ("SURGE ARRESTER FEEDBACK", 0),
    ("MES HIGH", 32),
    ("EMERGENCY 1", 27),
    ("EMERGENCY 2", 31),
    ("SMOKE DETECTOR ALARM", 33),
]

class StepperWidget(QFrame):
    def __init__(self, steps, parent=None):
        super().__init__(parent)
        self.steps = steps
        self.current_step = 0
        self.setMinimumHeight(80)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_current_step(self, step):
        self.current_step = step
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        w = self.width()
        h = self.height()
        n = len(self.steps)
        step_w = w // n
        for i, step in enumerate(self.steps):
            x = i * step_w
            color = QColor(0, 200, 0) if i == self.current_step else QColor(180, 180, 180)
            painter.setBrush(QBrush(color))
            painter.setPen(QPen(Qt.black, 2))
            painter.drawEllipse(x + 10, h//2 - 20, 40, 40)
            painter.setPen(Qt.black)
            painter.drawText(x + 10, h//2 + 40, step)
            if i < n - 1:
                painter.setPen(QPen(Qt.black, 3))
                painter.drawLine(x + 50, h//2, x + step_w + 10, h//2)

class MonitorTabQt(QWidget):
    def __init__(self, tag_manager, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.current_step = 0
        self.init_ui()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_status)
        self.timer.start(1000)

    def init_ui(self):
        layout = QVBoxLayout(self)
        # Stepper animation
        self.stepper = StepperWidget(PROCESS_STEPS)
        layout.addWidget(QLabel("<b>Cycle Animation</b>"))
        layout.addWidget(self.stepper)
        # Interlock status
        layout.addWidget(QLabel("<b>Interlock Status</b>"))
        self.interlock_grid = QGridLayout()
        self.interlock_labels = []
        for i, (desc, addr) in enumerate(INTERLOCKS):
            lbl = QLabel(desc)
            lbl.setStyleSheet("background: #eee; padding: 4px;")
            status = QLabel("?")
            status.setAlignment(Qt.AlignCenter)
            status.setFixedWidth(40)
            self.interlock_grid.addWidget(lbl, i, 0)
            self.interlock_grid.addWidget(status, i, 1)
            self.interlock_labels.append((lbl, status))
        layout.addLayout(self.interlock_grid)
        layout.addStretch()

    def update_status(self):
        # Animate step (for demo, just cycles through steps)
        self.current_step = (self.current_step + 1) % len(PROCESS_STEPS)
        self.stepper.set_current_step(self.current_step)
        # Update interlock status
        for i, (desc, addr) in enumerate(INTERLOCKS):
            value = self.tag_manager.get_value(addr)
            status_lbl = self.interlock_labels[i][1]
            if value is True:
                status_lbl.setText("OK")
                status_lbl.setStyleSheet("background: #cfc; color: #080; font-weight: bold;")
            elif value is False:
                status_lbl.setText("FAIL")
                status_lbl.setStyleSheet("background: #fcc; color: #800; font-weight: bold;")
            else:
                status_lbl.setText("?")
                status_lbl.setStyleSheet("background: #eee; color: #888;") 