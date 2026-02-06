import sys
from PyQt5.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QTreeWidget, QTreeWidgetItem, 
    QPushButton, QLineEdit, QHeaderView
)
from tags import TagManager

class TagSelectorDialogQt(QDialog):
    def __init__(self, tag_manager, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.selected_tag_address = None

        self.setWindowTitle("Select Tag")
        self.setMinimumSize(500, 400)
        self.init_ui()
        self.load_tags()

    def init_ui(self):
        layout = QVBoxLayout(self)

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search by name, address, or description...")
        self.search_box.textChanged.connect(self.filter_tags)
        layout.addWidget(self.search_box)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Name", "Address", "Type", "Description"])
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tree.itemDoubleClicked.connect(self.accept_selection)
        layout.addWidget(self.tree)

        self.ok_btn = QPushButton("OK")
        self.ok_btn.clicked.connect(self.accept_selection)
        layout.addWidget(self.ok_btn)

    def load_tags(self):
        self.tree.clear()
        for tag in self.tag_manager.list_tags():
            item = QTreeWidgetItem([
                str(tag.get('name', '')),
                str(tag.get('address', '')),
                str(tag.get('type', '')),
                str(tag.get('bit', '')),
                str(tag.get('description', ''))
            ])
            self.tree.addTopLevelItem(item)

    def filter_tags(self):
        search_text = self.search_box.text().lower()
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            name = item.text(0).lower()
            address = item.text(1).lower()
            description = item.text(3).lower()
            if search_text in name or search_text in address or search_text in description:
                item.setHidden(False)
            else:
                item.setHidden(True)

    def accept_selection(self):
        selected = self.tree.currentItem()
        if selected:
            self.selected_tag_address = selected.text(1) # Address is in the second column
            self.accept()
        else:
            self.reject()

    @staticmethod
    def select_tag(tag_manager, parent=None):
        dialog = TagSelectorDialogQt(tag_manager, parent)
        if dialog.exec_() == QDialog.Accepted:
            return dialog.selected_tag_address
        return None

# Example usage:
if __name__ == '__main__':
    import os
    import json

    # Create a dummy tags.json for testing
    if not os.path.exists('tags.json'):
        dummy_tags = [
            {'name': 'ServoReady', 'address': '100', 'type': 'coil', 'description': 'Servo ready status'},
            {'name': 'LaserReady', 'address': '101', 'type': 'coil', 'description': 'Laser ready status'}
        ]
        with open('tags.json', 'w') as f:
            json.dump(dummy_tags, f)

    app = QApplication(sys.argv)
    tm = TagManager()
    address = TagSelectorDialogQt.select_tag(tm)
    if address:
        print(f"Selected tag address: {address}")
    else:
        print("No tag selected.")
