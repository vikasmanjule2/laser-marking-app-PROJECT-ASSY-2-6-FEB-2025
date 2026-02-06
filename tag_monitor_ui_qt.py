from PyQt5.QtWidgets import QWidget, QVBoxLayout, QTreeWidget, QTreeWidgetItem, QHeaderView
from PyQt5.QtCore import QTimer, Qt
import datetime

class TagMonitorUIQt(QWidget):
    def __init__(self, tag_manager, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager

        self.setWindowTitle("Tag Monitor")
        self.layout = QVBoxLayout(self)

        # Create the tree widget for tag display
        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["Tag Name", "Address", "Value"])
        self.tree.header().setSectionResizeMode(QHeaderView.Stretch)
        self.layout.addWidget(self.tree)

        # Timer to update the view periodically
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_monitor)
        self.timer.start(1000)  # Update every second

        self.update_monitor()

    def update_monitor(self):
        """Refreshes the tree widget with the latest tag values using a thread-safe method."""
        self.tree.clear()
        all_tags_with_values = self.tag_manager.get_all_tags_with_values()

        for tag_info in all_tags_with_values:
            tag_name = tag_info.get('name', 'N/A')
            address = tag_info.get('address', 'N/A')
            value = tag_info.get('value')
            
            value_str = str(value) if value is not None else "N/A"

            tree_item = QTreeWidgetItem([str(tag_name), str(address), value_str])
            self.tree.addTopLevelItem(tree_item)

    def stop_updates(self):
        """Stops the timer when the tab is not visible or closed."""
        self.timer.stop()
