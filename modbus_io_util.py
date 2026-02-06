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
    def __init__(self, ip=None, port=502, modbus_client=None, client_lock=None):
        self.ip = ip
        self.port = port
        self.client = modbus_client  # Use shared client from poller
        self.client_lock = client_lock  # Thread lock for thread safety
        self.external_client = modbus_client is not None  # Track if using shared client
        
        # Only create own client if no shared client provided
        if not self.external_client and ip:
            self.client = ModbusTcpClient(ip, port=port, timeout=2)
            self.external_client = False

    def connect(self):
        """Only connect if using dedicated connection"""
        if not self.external_client:
            if self.client is None or not self.client.is_socket_open():
                self.client = ModbusTcpClient(self.ip, port=self.port, timeout=2)
                self.client.connect()

    def _ensure_connected(self):
        """Ensure connection - only needed for dedicated connections"""
        if not self.external_client:
            if self.client is None or not self.client.is_socket_open():
                return self.connect()
            return True
        return self.client is not None  # For shared client, just check if it exists

    def _close_connection(self):
        """
        Safely close the Modbus connection if we created it ourselves.
        Don't close shared connections from poller.
        """
        if self.external_client:
            return True  # Don't close shared connections
            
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
        """Write to coil with thread safety"""
        try:
            if not self._ensure_connected():
               print(f"[ModbusIOUtil] Not connected, cannot write to coil {address}")
               return False
            
            # Use lock if available (for shared connections)
            if self.external_client and self.client_lock:
                with self.client_lock:
                    rr = self.client.write_coil(address, value)
            else:
                rr = self.client.write_coil(address, value)
                
            if rr.isError():
                print(f"[ModbusIOUtil] Write error at address {address}: {rr}")
                return False
            print(f"[ModbusIOUtil] Wrote {value} to coil {address}")
            return True
        except Exception as e:
            print(f"[ModbusIOUtil] Exception writing to coil {address}: {e}")
            # Only close connection if it's our own
            if not self.external_client:
                self._close_connection()
            return False

    def read_input(self, address):
        """Read coil with thread safety"""
        try:
            if not self._ensure_connected():
                print(f"[ModbusIOUtil] Not connected, cannot read coil {address}")
                return None
            
            # Use lock if available (for shared connections)
            if self.external_client and self.client_lock:
                with self.client_lock:
                    rr = self.client.read_coils(address, count=1)
            else:
                rr = self.client.read_coils(address, count=1)
                
            if rr.isError():
                print(f"[ModbusIOUtil] Read error at address {address}: {rr}")
                return False
            return rr.bits[0]
        except Exception as e:
            print(f"[ModbusIOUtil] Exception reading coil {address}: {e}")
            # Only close connection if it's our own
            if not self.external_client:
                self._close_connection()
            return False

    def write_holding_register(self, address, value):
        """Write to holding register with thread safety"""
        try:
            if not self._ensure_connected():
               print(f"[ModbusIOUtil] Not connected, cannot write to register {address}")
               return False
            
            # Use lock if available (for shared connections)
            if self.external_client and self.client_lock:
                with self.client_lock:
                    rr = self.client.write_register(address, value)
            else:
                rr = self.client.write_register(address, value)
                
            if rr.isError():
                print(f"[ModbusIOUtil] Write error at register {address}: {rr}")
                return False
            print(f"[ModbusIOUtil] Wrote {value} to register {address}")
            return True
        except Exception as e:
            print(f"[ModbusIOUtil] Exception writing to register {address}: {e}")
            if not self.external_client:
                self._close_connection()
            return False

    def read_holding_register(self, address):
        """Read holding register with thread safety"""
        try:
            if not self._ensure_connected():
                print(f"[ModbusIOUtil] Not connected, cannot read register {address}")
                return None
            
            # Use lock if available (for shared connections)
            if self.external_client and self.client_lock:
                with self.client_lock:
                    rr = self.client.read_holding_registers(address, count=1)
            else:
                rr = self.client.read_holding_registers(address, count=1)
                
            if rr.isError():
                print(f"[ModbusIOUtil] Read error at register {address}: {rr}")
                return None
            return rr.registers[0] if rr.registers else None
        except Exception as e:
            print(f"[ModbusIOUtil] Exception reading register {address}: {e}")
            if not self.external_client:
                self._close_connection()
            return None

    # def write_holding_register(self, address, value):
    #     """Write a single holding register (for servo control)"""
    #     try:
    #         if not self._ensure_connected():
    #             print(f"[ModbusIOUtil] Not connected, cannot write to holding register {address}")
    #             return False
            
    #         # Convert value to int if needed
    #         int_value = int(value)
            
    #         rr = self.client.write_register(address, int_value)
    #         if rr.isError():
    #             print(f"[ModbusIOUtil] Write error at holding register {address}: {rr}")
    #             return False
            
    #         print(f"[ModbusIOUtil] Wrote {int_value} to holding register {address}")
    #         return True
    #     except Exception as e:
    #         print(f"[ModbusIOUtil] Exception writing to holding register {address}: {e}")
    #         self._close_connection()
    #         return False

    # def read_holding_register(self, address):
    #     """Read a single holding register (for servo position/status)"""
    #     try:
    #         if not self._ensure_connected():
    #             print(f"[ModbusIOUtil] Not connected, cannot read holding register {address}")
    #             return None
            
    #         rr = self.client.read_holding_registers(address, count=1)
    #         if rr.isError():
    #             print(f"[ModbusIOUtil] Read error at holding register {address}: {rr}")
    #             return None
    #         return rr.registers[0]
    #     except Exception as e:
    #         print(f"[ModbusIOUtil] Exception reading holding register {address}: {e}")
    #         self._close_connection()
    #         return None

    def write_multiple_holding_registers(self, address, values):
        """Write multiple holding registers"""
        try:
            if not self._ensure_connected():
                print(f"[ModbusIOUtil] Not connected, cannot write to holding registers starting at {address}")
                return False
            int_values = [int(v) for v in values]
            # Use lock if available (for shared connections)
            if self.external_client and self.client_lock:
                with self.client_lock:
                    rr = self.client.write_registers(address, value)
            else:
                rr = self.client.write_registers(address, value)
                
            if rr.isError():
                print(f"[ModbusIOUtil] Write error at register {address}: {rr}")
                return False
            print(f"[ModbusIOUtil] Wrote {value} to register {address}")
            return True
        except Exception as e:
            print(f"[ModbusIOUtil] Exception writing to register {address}: {e}")
            if not self.external_client:
                self._close_connection()
            return False


        #     # Convert values to int list
        #     int_values = [int(v) for v in values]
            
        #     rr = self.client.write_registers(address, int_values)
        #     if rr.isError():
        #         print(f"[ModbusIOUtil] Write error at holding registers {address}: {rr}")
        #         return False
            
        #     print(f"[ModbusIOUtil] Wrote {len(int_values)} values to holding registers starting at {address}")
        #     return True
        # except Exception as e:
        #     print(f"[ModbusIOUtil] Exception writing to holding registers {address}: {e}")
        #     self._close_connection()
        #     return False

    # def read_multiple_holding_registers(self, address, count):

        
    #     """Read multiple holding registers"""
    #     try:
    #         if not self._ensure_connected():
    #             print(f"[ModbusIOUtil] Not connected, cannot read holding registers starting at {address}")
    #             return None
            
    #         rr = self.client.read_holding_registers(address, count=count)
    #         if rr.isError():
    #             print(f"[ModbusIOUtil] Read error at holding registers {address}: {rr}")
    #             return None
    #         return rr.registers
    #     except Exception as e:
    #         print(f"[ModbusIOUtil] Exception reading holding registers {address}: {e}")
    #         self._close_connection()
    #         return None

# Example usage
if __name__ == '__main__':
    modbus = ModbusIOUtil('127.0.0.1', 502)
    modbus.connect()
    print('Input 1:', modbus.read_input(1))
    modbus.write_output(2, True)