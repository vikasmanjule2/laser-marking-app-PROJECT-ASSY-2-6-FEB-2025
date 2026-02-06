from PyQt5.QtWidgets import QWidget, QVBoxLayout, QGridLayout, QLabel, QFrame, QScrollArea, QGroupBox
from PyQt5.QtCore import QTimer, Qt
from PyQt5.QtGui import QPainter, QColor, QBrush

class LedIndicator(QWidget):
    """A simple LED indicator widget."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(24, 24)
        self.state = False  # Default to OFF

    def setState(self, state):
        if self.state != state:
            self.state = state
            self.update()  # Trigger a repaint

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        color = QColor('green') if self.state else QColor('red')
        
        painter.setBrush(QBrush(color))
        painter.setPen(Qt.NoPen)
        
        rect = self.rect()
        diameter = min(rect.width(), rect.height()) - 4
        x = int(rect.center().x() - diameter / 2)
        y = int(rect.center().y() - diameter / 2)
        d = int(diameter)
        painter.drawEllipse(x, y, d, d)

class IOStatusUIQt(QWidget):
    def __init__(self, tag_manager, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.input_widgets = {}
        self.output_widgets = {}

        self.setWindowTitle("I/O Status")
        main_layout = QVBoxLayout(self)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        main_layout.addWidget(scroll_area)

        container_widget = QWidget()
        scroll_area.setWidget(container_widget)
        container_layout = QVBoxLayout(container_widget)

        # Inputs Frame
        inputs_frame = QFrame()
        inputs_frame.setFrameShape(QFrame.StyledPanel)
        inputs_layout = QVBoxLayout(inputs_frame)
        inputs_label = QLabel("<b>Inputs</b>")
        inputs_label.setStyleSheet("font: 18px;")  
        self.inputs_grid = QGridLayout()
        inputs_layout.addWidget(inputs_label)
        inputs_layout.addLayout(self.inputs_grid)
        container_layout.addWidget(inputs_frame)

        # Outputs Frame
        outputs_frame = QFrame()
        outputs_frame.setFrameShape(QFrame.StyledPanel)
        outputs_layout = QVBoxLayout(outputs_frame)
        outputs_label = QLabel("<b>Outputs</b>")
        outputs_label.setStyleSheet("font: 18px;")  
        self.outputs_grid = QGridLayout()
        outputs_layout.addWidget(outputs_label)
        outputs_layout.addLayout(self.outputs_grid)
        container_layout.addWidget(outputs_frame)

        container_layout.addStretch()

        self.populate_io_points()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_status)
        self.timer.start(500)

    def populate_io_points(self):
        all_tags = self.tag_manager.get_all_tags_with_values()
        all_tags_sorted = sorted(all_tags, key=lambda x: int(x.get('address', 0)))

        MAX_ROWS_PER_GROUP = 16
        self.input_widgets = {}
        self.output_widgets = {}

        # Separate input/output tags
        input_tags = [tag for tag in all_tags_sorted if tag.get('direction', '').lower() == 'input' and  tag.get('type', '').lower() == 'discrete_input']
        output_tags = [tag for tag in all_tags_sorted if tag.get('direction', '').lower() == 'output']

        # Clear existing widgets from grids
        while self.inputs_grid.count():
            item = self.inputs_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        while self.outputs_grid.count():
            item = self.outputs_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # --- INPUT TAG GROUPS ---
        for group_index in range(0, len(input_tags), MAX_ROWS_PER_GROUP):
            group_box = QGroupBox(f"Tags {group_index + 1} - {group_index + MAX_ROWS_PER_GROUP}")
            group_box.setStyleSheet("QGroupBox { font: 17px; font-weight: bold; color: navy; border: 2px solid black; border-radius: 5px; margin-top: 10px; }")
            group_layout = QGridLayout(group_box)

            for i in range(MAX_ROWS_PER_GROUP):
                tag_index = group_index + i
                if tag_index >= len(input_tags):
                    break
                tag = input_tags[tag_index]
                name = tag.get('name', 'N/A')
                address = tag.get('address', 'N/A')
                label = QLabel(f"{name} ({address})")
                label.setStyleSheet("font: 15px; font-weight: bold;")
                indicator = LedIndicator()

                group_layout.addWidget(indicator, i, 0)
                group_layout.addWidget(label, i, 1)
                self.input_widgets[address] = indicator

            col = group_index // MAX_ROWS_PER_GROUP
            self.inputs_grid.addWidget(group_box, 0, col)

        # --- OUTPUT TAG GROUPS ---
        for group_index in range(0, len(output_tags), MAX_ROWS_PER_GROUP):
            tag_start = 65 + group_index
            tag_end = tag_start + MAX_ROWS_PER_GROUP - 1
            group_box = QGroupBox(f"Tags {tag_start} - {tag_end}")
            group_box.setStyleSheet("QGroupBox { font: 17px; font-weight: bold; color: navy; border: 2px solid black; border-radius: 5px; margin-top: 10px; }")
            group_layout = QGridLayout(group_box)

            for i in range(MAX_ROWS_PER_GROUP):
                tag_index = group_index + i
                if tag_index >= len(output_tags):
                    break
                tag = output_tags[tag_index]
                name = tag.get('name', 'N/A')
                address = tag.get('address', 'N/A')
                label = QLabel(f"{name} ({address})")
                label.setStyleSheet("font: 15px; font-weight: bold;")
                indicator = LedIndicator()

                group_layout.addWidget(indicator, i, 0)
                group_layout.addWidget(label, i, 1)
                self.output_widgets[address] = indicator

            col = group_index // MAX_ROWS_PER_GROUP
            self.outputs_grid.addWidget(group_box, 0, col)

    def update_status(self):
        # Atomically get a snapshot of all tag values to prevent race conditions
        all_tags_with_values = self.tag_manager.get_all_tags_with_values()
        value_map = {tag['address']: tag.get('value') for tag in all_tags_with_values}

        for address, indicator in self.input_widgets.items():
            value = value_map.get(address)
            indicator.setState(bool(value))
            
        for address, indicator in self.output_widgets.items():
            value = value_map.get(address)
            indicator.setState(bool(value))

    def stop_updates(self):
        self.timer.stop()

