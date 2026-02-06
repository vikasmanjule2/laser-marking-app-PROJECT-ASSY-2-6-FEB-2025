import sys
from PyQt5.QtWidgets import (
    QApplication, QGraphicsItem, QGraphicsPixmapItem, QMenu, QInputDialog, QMessageBox
)
from PyQt5.QtCore import Qt, QPointF, pyqtSignal, QRectF
from PyQt5.QtGui import QPixmap, QPainter, QColor, QPen

from tag_selector_dialog_qt import TagSelectorDialogQt

class EquipmentItem(QGraphicsPixmapItem):
    """A custom QGraphicsItem to represent a piece of equipment on the plant layout."""
    itemDeleted = pyqtSignal(QGraphicsPixmapItem) # Signal emitted when item is deleted
    def __init__(self, name, pixmap, icon_path, tag_manager, parent=None):
        super().__init__(pixmap, parent)
        self.name = name
        self.icon_path = icon_path
        self.tag_manager = tag_manager
        self.tag_address = None

        self.setFlags(
            QGraphicsItem.ItemIsMovable |
            QGraphicsItem.ItemIsSelectable |
            QGraphicsItem.ItemSendsGeometryChanges
        )

    def contextMenuEvent(self, event):
        menu = QMenu()
        resize_action = menu.addAction("Resize")
        bind_tag_action = menu.addAction("Bind Tag")
        delete_action = menu.addAction("Delete")

        action = menu.exec_(event.screenPos())

        if action == resize_action:
            self.resize_item()
        elif action == bind_tag_action:
            self.bind_tag()
        elif action == delete_action:
            self.delete_item()

    def resize_item(self):
        current_size = self.pixmap().width()
        new_size, ok = QInputDialog.getInt(
            None, "Resize Item", "Enter new size (width in pixels):", 
            current_size, 32, 512, 1
        )
        if ok:
            scaled_pixmap = self.pixmap().scaled(
                new_size, new_size, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            self.setPixmap(scaled_pixmap)

    def bind_tag(self):
        address = TagSelectorDialogQt.select_tag(self.tag_manager)
        if address:
            self.tag_address = address
            self.setToolTip(f"Tag: {self.tag_address} - {self.tag_manager.get_tag_info(self.tag_address).get('name', 'N/A')}")
            print(f"Bound {self.name} to tag {self.tag_address}")

    def delete_item(self):
        reply = QMessageBox.question(
            None, 'Delete Item',
            f"Are you sure you want to delete '{self.name}'?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.itemDeleted.emit(self) # Notify the scene
            self.scene().removeItem(self)

    def itemChange(self, change, value):
        # This method is called by the scene to notify of changes.
        # If the item is moved, we might want to snap to a grid or perform other actions.
        if change == QGraphicsItem.ItemPositionHasChanged:
            # Example: print new position
            # print(f"{self.name} moved to {value}")
            pass
        return super().itemChange(change, value)

class TowerLampIndicatorItem(QGraphicsItem):
    """A QGraphicsItem that displays a vertical stack of tower lamp squares (red, amber, green, blue, white)."""
    def __init__(self, tag_manager, addresses, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.addresses = addresses  # Dict: {'red': ..., 'amber': ..., 'green': ..., 'blue': ..., 'white': ...}
        self.square_size = 28
        self.gap = 8
        self.blinking = {'red': False, 'amber': False, 'green': False, 'blue': False, 'white': False}
        self.blink_state = True
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        self.setToolTip("Tower Lamp Status")

    def boundingRect(self):
        # 5 squares stacked vertically
        total_height = 5 * self.square_size + 4 * self.gap
        return QRectF(0, 0, self.square_size, total_height)

    def paint(self, painter, option, widget):
        colors = {
            'red': QColor(220, 0, 0),
            'amber': QColor(255, 180, 0),
            'green': QColor(0, 180, 0),
            'blue': QColor(0, 100, 255),
            'white': QColor(255, 255, 255)
        }
        # Get tag values
        vals = {}
        for color in ['red', 'amber', 'green', 'blue', 'white']:
            addr = self.addresses.get(color)
            vals[color] = bool(self.tag_manager.get_value(addr)) if addr is not None else False
        # Blinking logic
        for color in self.blinking:
            if self.blinking[color] and not self.blink_state:
                vals[color] = False
        # Draw squares
        for i, color in enumerate(['red', 'amber', 'green', 'blue', 'white']):
            y = i * (self.square_size + self.gap)
            on = vals[color]
            color_val = colors[color] if on else QColor(40, 40, 40)
            painter.setBrush(color_val)
            painter.setPen(QPen(Qt.black, 2))
            painter.drawRect(0, y, self.square_size, self.square_size)

    def set_blinking(self, color, blinking):
        if color in self.blinking:
            self.blinking[color] = blinking
            self.update()

    def set_blink_state(self, state):
        self.blink_state = state
        self.update()

    def update_status(self):
        self.update()

# Example of how to use it (for testing)
if __name__ == '__main__':
    from tags import TagManager
    import os

    app = QApplication(sys.argv)

    # Dummy scene for testing
    scene = QApplication.instance().scene() # This is a trick to get a scene for a standalone item
    if not scene:
        scene = QGraphicsScene()

    # Dummy tag manager
    if not os.path.exists('tags.json'):
        with open('tags.json', 'w') as f: f.write('[]')
    tm = TagManager()

    # Dummy pixmap
    pix = QPixmap(64, 64)
    pix.fill(QColor("lightblue"))

    item = EquipmentItem("Test Equipment", pix, "./dummy_icon.png", tm)
    scene.addItem(item)

    # This won't show anything, it just tests the class logic.
    # To see it, you'd need a QGraphicsView.
    print("EquipmentItem created. Right-click functionality can be tested in a full app.")
