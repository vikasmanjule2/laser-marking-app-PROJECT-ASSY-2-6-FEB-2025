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
        # Track written coil states for restoration after reconnection
        self._coil_states = {}  # {address: value}
        self._was_connected = False  # Track if we were previously connected

    def connect(self):
        if self.client is None or not self.client.is_socket_open():
            was_disconnected = self._was_connected and (self.client is None or not self.client.is_socket_open())
            
            self.client = ModbusTcpClient(self.ip, port=self.port, timeout=2)
            connected = self.client.connect()
            
            if connected:
                self._was_connected = True
                # If we just reconnected after a disconnection, restore coil states
                if was_disconnected and self._coil_states:
                    print(f"[ModbusIOUtil] Reconnected - restoring {len(self._coil_states)} coil states...")
                    self._restore_coil_states()
            
            return connected
        return True

    def _ensure_connected(self):
        
        if self.client is None or not self.client.is_socket_open():
            return self.connect()
        return True
    
    def _restore_coil_states(self):
        """Restore previously written coil states after reconnection"""
        try:
            for address, value in self._coil_states.items():
                try:
                    rr = self.client.write_coil(address, value)
                    if not rr.isError():
                        print(f"[ModbusIOUtil] Restored coil {address} to {value}")
                    else:
                        print(f"[ModbusIOUtil] Failed to restore coil {address}: {rr}")
                except Exception as e:
                    print(f"[ModbusIOUtil] Exception restoring coil {address}: {e}")
        except Exception as e:
            print(f"[ModbusIOUtil] Error during coil state restoration: {e}")
        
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
            
            rr = self.client.write_coil(address, value)
            if rr.isError():
                print(f"[ModbusIOUtil] Write error at address {address}: {rr}")
                return False
            
            # Track the coil state for restoration after reconnection
            self._coil_states[address] = value
            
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
            
            rr = self.client.read_coils(address, count=1)
            if rr.isError():
                print(f"[ModbusIOUtil] Read error at address {address}: {rr}")
                return False
            return rr.bits[0]
        except Exception as e:
            print(f"[ModbusIOUtil] Exception reading coil {address}: {e}")
            return False

    def write_holding_register(self, address, value):
        """Write a single holding register (for servo control)"""
        try:
            if not self._ensure_connected():
                print(f"[ModbusIOUtil] Not connected, cannot write to holding register {address}")
                return False
            
            # Convert value to int if needed
            int_value = int(value)
            
            rr = self.client.write_register(address, int_value)
            if rr.isError():
                print(f"[ModbusIOUtil] Write error at holding register {address}: {rr}")
                return False
            
            print(f"[ModbusIOUtil] Wrote {int_value} to holding register {address}")
            return True
        except Exception as e:
            print(f"[ModbusIOUtil] Exception writing to holding register {address}: {e}")
            self._close_connection()
            return False

    def read_holding_register(self, address):
        """Read a single holding register (for servo position/status)"""
        try:
            if not self._ensure_connected():
                print(f"[ModbusIOUtil] Not connected, cannot read holding register {address}")
                return None
            
            rr = self.client.read_holding_registers(address, count=1)
            if rr.isError():
                print(f"[ModbusIOUtil] Read error at holding register {address}: {rr}")
                return None
            return rr.registers[0]
        except Exception as e:
            print(f"[ModbusIOUtil] Exception reading holding register {address}: {e}")
            self._close_connection()
            return None

    def write_multiple_holding_registers(self, address, values):
        """Write multiple holding registers"""
        try:
            if not self._ensure_connected():
                print(f"[ModbusIOUtil] Not connected, cannot write to holding registers starting at {address}")
                return False
            
            # Convert values to int list
            int_values = [int(v) for v in values]
            
            rr = self.client.write_registers(address, int_values)
            if rr.isError():
                print(f"[ModbusIOUtil] Write error at holding registers {address}: {rr}")
                return False
            
            print(f"[ModbusIOUtil] Wrote {len(int_values)} values to holding registers starting at {address}")
            return True
        except Exception as e:
            print(f"[ModbusIOUtil] Exception writing to holding registers {address}: {e}")
            self._close_connection()
            return False

    def read_multiple_holding_registers(self, address, count):
        """Read multiple holding registers"""
        try:
            if not self._ensure_connected():
                print(f"[ModbusIOUtil] Not connected, cannot read holding registers starting at {address}")
                return None
            
            rr = self.client.read_holding_registers(address, count=count)
            if rr.isError():
                print(f"[ModbusIOUtil] Read error at holding registers {address}: {rr}")
                return None
            return rr.registers
        except Exception as e:
            print(f"[ModbusIOUtil] Exception reading holding registers {address}: {e}")
            self._close_connection()
            return None

# Example usage
if __name__ == '__main__':
    modbus = ModbusIOUtil('127.0.0.1', 502)
    modbus.connect()
    print('Input 1:', modbus.read_input(1))
    modbus.write_output(2, True) 