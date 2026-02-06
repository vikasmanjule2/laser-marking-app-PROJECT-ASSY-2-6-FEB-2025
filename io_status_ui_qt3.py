from PyQt5.QtWidgets import QWidget, QVBoxLayout, QGridLayout, QLabel, QFrame, QScrollArea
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
        self.inputs_grid = QGridLayout()
        inputs_layout.addWidget(inputs_label)
        inputs_layout.addLayout(self.inputs_grid)
        container_layout.addWidget(inputs_frame)

        # Outputs Frame
        outputs_frame = QFrame()
        outputs_frame.setFrameShape(QFrame.StyledPanel)
        outputs_layout = QVBoxLayout(outputs_frame)
        outputs_label = QLabel("<b>Outputs</b>")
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

        MAX_ROWS_PER_COL = 16  # Each column contains 16 tags 
        COL_WIDTH = 2          # Label and LED occupy 2 columns per tag

        self.input_widgets = {}
        self.output_widgets = {}

        # Separate inputs and outputs
        input_tags = [tag for tag in all_tags_sorted if tag.get('direction', '').lower() == 'input' and tag.get('type','').lower() == 'discrete_input']
        output_tags = [tag for tag in all_tags_sorted if tag.get('direction', '').lower() == 'output']

        # Layout variables
        input_row = input_col = 0
        output_row = output_col = 0

        # --- INPUT TAGS ---
        for i, tag in enumerate(input_tags):
            if i % MAX_ROWS_PER_COL == 0:
                title = QLabel(f"Tags {i + 1} - {i + MAX_ROWS_PER_COL}")
                title.setStyleSheet("font-weight: bold; color: navy; padding: 6px;")
                self.inputs_grid.addWidget(title, input_row, input_col * COL_WIDTH, 1, COL_WIDTH)
                input_row += 1

            name = tag.get('name', 'N/A')
            address = tag.get('address', 'N/A')
            label = QLabel(f"{str(name)} ({str(address)})")
            indicator = LedIndicator()

            self.inputs_grid.addWidget(indicator, input_row, input_col * COL_WIDTH)
            self.inputs_grid.addWidget(label, input_row, input_col * COL_WIDTH + 1)
            self.input_widgets[address] = indicator

            input_row += 1
            if input_row >= MAX_ROWS_PER_COL + 1:  # +1 for the title row
                input_row = 0
                input_col += 1

        # --- OUTPUT TAGS ---
        for i, tag in enumerate(output_tags):
            if i % MAX_ROWS_PER_COL == 0:
                tag_start = 65 + i
                tag_end = tag_start + MAX_ROWS_PER_COL - 1
                title = QLabel(f"Tags {tag_start} - {tag_end}")
                title.setStyleSheet("font-weight: bold; color: navy; padding: 6px;")
                self.outputs_grid.addWidget(title, output_row, output_col * COL_WIDTH, 1, COL_WIDTH)
                output_row += 1

            name = tag.get('name', 'N/A')
            address = tag.get('address', 'N/A')
            label = QLabel(f"{str(name)} ({str(address)})")
            indicator = LedIndicator()

            self.outputs_grid.addWidget(indicator, output_row, output_col * COL_WIDTH)
            self.outputs_grid.addWidget(label, output_row, output_col * COL_WIDTH + 1)
            self.output_widgets[address] = indicator

            output_row += 1
            if output_row >= MAX_ROWS_PER_COL + 1:  # +1 for the title row
                output_row = 0
                output_col += 1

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
