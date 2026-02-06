from pymodbus.client import ModbusTcpClient
import socket
import time

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QFrame, QGridLayout,
    QGroupBox, QScrollArea, QSizePolicy, QGraphicsItem, QGraphicsScene, QGraphicsView, QGraphicsTextItem, QGraphicsRectItem, QMessageBox, QDialog, QLineEdit, QFormLayout,
    QCheckBox, QComboBox, QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QTextEdit, QSpinBox, QDoubleSpinBox, QTabWidget, QProgressBar, QInputDialog
)
from PyQt5.QtCore import Qt, QRectF, QPointF, QTimer, pyqtSignal, QThread

class ModbusIOUtil:
    def __init__(self, ip, port):
        self.ip = ip
        self.port = port
        self.client = None

    def connect(self):
        if self.client is None or not self.client.is_socket_open():
            self.client = ModbusTcpClient(self.ip, port=self.port, timeout=2)
            self.client.connect()

    def _ensure_connected(self):
        
        if self.client is None or not self.client.is_socket_open():
            return self.connect()
        return True
        
    def _close_connection(self):
        """
        Safely close the Modbus connection if it exists and is open.
        
        Returns:
            bool: True if the connection was closed successfully or was already closed,
                  False if an error occurred during closing.
        """
        if self.client is None:
            return True
            
        try:
            if hasattr(self.client, 'is_socket_open') and self.client.is_socket_open():
                self.client.close()
                print("[ModbusIO] Successfully closed Modbus connection")
                return True
            return True
        except Exception as e:
            error_msg = f"Error closing Modbus connection: {e}"
            print(f"[ERROR] {error_msg}")
            return False
        finally:
            self.client = None
    def write_output(self, address, value):
        # self.connect()s
        try:
            if not self._ensure_connected():
               print(f"[ModbusIOUtil] Not connected, cannot write to coil {address}")
               return False
            
            rr = self.client.write_coil(address, value, slave=1)
            if rr.isError():
                print(f"[ModbusIOUtil] Write error at address {address}: {rr}")
                return False
            print(f"[ModbusIOUtil] Wrote {value} to coil {address}")
            return True
        except Exception as e:
            print(f"[ModbusIOUtil] Exception writing to coil {address}: {e}")
            # QMessageBox.warning(self, "Modbus diconnected", f"[ModbusIOUtil] Exception writing to coil {address}: {e}") 
            self._close_connection()
            return False

    def read_input(self, address):
        # self.connect()
        try:

            if not self._ensure_connected():
                print(f"[ModbusIOUtil] Not connected, cannot read coil {address}")
                return None
            
            rr = self.client.read_coils(address, count=1, slave=1)
            if rr.isError():
                print(f"[ModbusIOUtil] Read error at address {address}: {rr}")
                return False
            return rr.bits[0]
        except Exception as e:
            print(f"[ModbusIOUtil] Exception reading coil {address}: {e}")
            return False

# Example usage
if __name__ == '__main__':
    modbus = ModbusIOUtil('127.0.0.1', 502)
    modbus.connect()
    print('Input 1:', modbus.read_input(1))
    modbus.write_output(2, True) 