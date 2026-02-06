import socket
import json
import time
import threading
import sys
import traceback
import datetime
from tags import TagManager
from python_modbus_poller import PythonModbusPoller
from PyQt5.QtCore import QObject, pyqtSignal

class ModbusStatusNotifier(QObject):
    status_changed = pyqtSignal(str, str)  # status_text, color
    def __init__(self):
        super().__init__()

class UnifiedModbusPoller:
    """Unified Modbus poller that can use either Python or C++ implementation"""
    
    def __init__(self, ip, port, tag_manager, poll_interval=0.2, implementation='auto', service_host='127.0.0.1', service_port=15020, ui_logger=None):
        print(f"[DEBUG] UnifiedModbusPoller __init__: ip={ip}, port={port}, implementation={implementation}")
        self.ip = ip
        self.port = port
        self.tag_manager = tag_manager
        self.poll_interval = poll_interval
        self.implementation = implementation  # 'python', 'cpp', or 'auto'
        self.service_host = service_host
        self.service_port = service_port
        self._stop = False
        self._thread = None
        self.current_impl = None
        self.fallback_to_python = False
        self.ui_logger = ui_logger
        self.last_poll_ok = False
        self.last_poll_time = None
        self.last_poll_error = None
        self.status_notifier = ModbusStatusNotifier()
        
    def start(self):
        print("[DEBUG] UnifiedModbusPoller.start() called")
        if self._thread is None or not self._thread.is_alive():
            self._stop = False
            self._thread = threading.Thread(target=self._poll_loop, daemon=True)
            self._thread.start()
            print("[DEBUG] UnifiedModbusPoller: Polling thread started")
            
    def stop(self):
        """Stop polling"""
        self._stop = True
        if self.current_impl:
            self.current_impl.stop()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.2)
            
    def set_implementation(self, implementation):
        """Change the implementation ('python', 'cpp', or 'auto')"""
        if self.implementation != implementation:
            self.implementation = implementation
            if self.current_impl:
                self.current_impl.stop()
                self.current_impl = None
            self.fallback_to_python = False
            
    def set_ui_logger(self, ui_logger):
        self.ui_logger = ui_logger
        if self.current_impl and hasattr(self.current_impl, 'ui_logger'):
            self.current_impl.ui_logger = ui_logger
            
    def _poll_loop(self):
        print("[DEBUG] Entering UnifiedModbusPoller._poll_loop")
        try:
            while not self._stop:
                try:
                    if self.current_impl is None:
                        self._select_implementation()
                    
                    if self.current_impl:
                        print("[DEBUG] Polling once with current_impl")
                        # poll_once_with_status is now handled by the status_callback in PythonModbusPoller
                        # So we just call poll_once (or poll_once_with_status if needed for other impls)
                        if hasattr(self.current_impl, 'poll_once_with_status'):
                            self.current_impl.poll_once_with_status()
                        else:
                            self.current_impl.poll_once()
                        self.last_poll_ok = True
                        self.last_poll_time = datetime.datetime.now()  # Use datetime for UI compatibility
                        self.last_poll_error = None
                    else:
                        print("[DEBUG] No Modbus implementation available.")
                        self.last_poll_ok = False
                        self.last_poll_error = "No Modbus implementation available"
                        if self.ui_logger:
                            self.ui_logger(f"Modbus: {self.last_poll_error}")
                        # Emit status_changed signal for UI
                        status_str = "No Modbus implementation available"
                        color = "gray"
                        print(f"[DEBUG] Emitting status_changed: {status_str}, {color}")
                        self.status_notifier.status_changed.emit(status_str, color)
                        time.sleep(self.poll_interval * 2)
                        continue

                    time.sleep(self.poll_interval)
                
                except Exception as e:
                    # Log the specific error within the loop and attempt to recover
                    error_msg = f"Error during Modbus poll cycle: {e}"
                    print(f"[DEBUG] {error_msg}")
                    self.last_poll_ok = False
                    self.last_poll_error = str(e)
                    if self.ui_logger:
                        self.ui_logger(f"Modbus: {error_msg}")
                    # Emit status_changed signal for UI
                    status_str = f"Error: {self.last_poll_error}" if self.last_poll_error else "No Response"
                    color = "red"
                    print(f"[DEBUG] Emitting status_changed: {status_str}, {color}")
                    self.status_notifier.status_changed.emit(status_str, color)
                    
                    print(error_msg, file=sys.stderr)
                    traceback.print_exc(file=sys.stderr)
                    sys.stderr.flush()
                    
                    # Attempt to recover by switching implementation
                    self._handle_implementation_error()
                    time.sleep(self.poll_interval * 2) # Wait a bit longer after an error
                    
        except Exception as e:
            error_msg = f"FATAL ERROR in UnifiedModbusPoller thread: {e}"
            print(f"[DEBUG] {error_msg}")
            if self.ui_logger:
                self.ui_logger(f"Modbus: {error_msg}")
            traceback.print_exc(file=sys.stderr)
            sys.stderr.flush()
            
    def _select_implementation(self):
        """Select the appropriate Modbus implementation based on configuration"""
        print(f"[DEBUG] _select_implementation: implementation={self.implementation}, fallback_to_python={self.fallback_to_python}")
        
        if self.implementation == 'python' or self.fallback_to_python:
            self._use_python_implementation()
        elif self.implementation == 'cpp':
            if not self._use_cpp_implementation():
                if self.implementation == 'auto':
                    print("C++ implementation failed, falling back to Python")
                    self.fallback_to_python = True
                    self._use_python_implementation()
                else:
                    print("C++ implementation failed and no fallback allowed")
                    self.current_impl = None
        elif self.implementation == 'auto':
            # Try C++ first, fall back to Python
            if not self._use_cpp_implementation():
                print("C++ implementation failed, falling back to Python")
                self.fallback_to_python = True
                self._use_python_implementation()
        else:
            print(f"Unknown implementation: {self.implementation}, using Python")
            self._use_python_implementation()
            
    def _use_python_implementation(self):
        """Switch to Python implementation"""
        try:
            if self.current_impl:
                self.current_impl.stop()
            # Pass a status_callback that emits the status_notifier signal
            def status_callback(status_str, status_type):
                color = "green" if status_type == "ok" else ("orange" if status_type == "warning" else "red")
                self.status_notifier.status_changed.emit(status_str, color)
            self.current_impl = PythonModbusPoller(
                self.ip, self.port, self.tag_manager, self.poll_interval, self.ui_logger, status_callback
            )
            # Start the Python implementation to initialize the Modbus client
            self.current_impl.start()
            print("Using Python Modbus implementation")
            return True
        except Exception as e:
            print(f"Failed to initialize Python Modbus implementation: {e}")
            self.current_impl = None
            return False
            
    def _use_cpp_implementation(self):
        """Switch to C++ implementation"""
        try:
            if self.current_impl:
                self.current_impl.stop()
            self.current_impl = CppModbusPoller(
                self.ip, self.port, self.tag_manager, self.poll_interval,
                self.service_host, self.service_port
            )
            print("Using C++ Modbus implementation")
            return True
        except Exception as e:
            print(f"Failed to initialize C++ Modbus implementation: {e}")
            self.current_impl = None
            return False
            
    def _handle_implementation_error(self):
        """Handle implementation errors with fallback logic"""
        if self.implementation == 'auto' and not self.fallback_to_python:
            print("C++ implementation failed, falling back to Python")
            self.fallback_to_python = True
            self._use_python_implementation()
        elif self.implementation == 'cpp' and not self.fallback_to_python:
            print("C++ implementation failed, falling back to Python")
            self.fallback_to_python = True
            self._use_python_implementation()
        else:
            # Set all tags to None on error
            for tag in self.tag_manager.tags:
                self.tag_manager.set_value(tag['address'], None)
                
    def get_status(self):
        """Get current Modbus connection status for UI (DEPRECATED: use get_polling_health()['status'] instead)."""
        # For UI, use get_polling_health()['status'] for accurate connection state.
        health = self.get_polling_health()
        return health['status']

    def get_polling_health(self):
        """Get polling health information for UI and diagnostics."""
        return {
            'ok': self.last_poll_ok,
            'last_poll_time': self.last_poll_time,
            'last_poll_error': self.last_poll_error,
            # This status string is what should be shown in the UI
            'status': "Polling OK" if self.last_poll_ok else (f"Error: {self.last_poll_error}" if self.last_poll_error else "No Response")
        }


class CppModbusPoller:
    """Wrapper for C++ Modbus service implementation"""
    
    def __init__(self, ip, port, tag_manager, poll_interval=0.5, service_host='127.0.0.1', service_port=15020):
        self.ip = ip
        self.port = port
        self.tag_manager = tag_manager
        self.poll_interval = poll_interval
        self.service_host = service_host
        self.service_port = service_port
        self._stop = False
        
    def start(self):
        """Start polling (not used in unified implementation)"""
        pass
        
    def stop(self):
        """Stop polling"""
        self._stop = True
        
    def poll_once(self):
        """Poll once using C++ service"""
        tags_to_poll = []
        for tag in self.tag_manager.tags:
            # Convert tag address to proper Modbus address
            modbus_address = self._convert_to_modbus_address(tag['address'], tag['type'])
            tags_to_poll.append({
                'tag': str(tag['address']),
                'type': str(tag['type']),
                'address': str(modbus_address)
            })
        request = {
            'cmd': 'poll',
            'ip': self.ip,
            'port': self.port,
            'tags': tags_to_poll
        }
        try:
            with socket.create_connection((self.service_host, self.service_port), timeout=2) as sock:
                sock.sendall((json.dumps(request) + '\n').encode('utf-8'))
                response = self._recv_all(sock)
                data = json.loads(response)
                for tag, value in data.get('results', {}).items():
                    self.tag_manager.set_value(tag, value)
        except Exception as e:
            print(f"Error communicating with C++ Modbus service: {e}")
            raise e

    def _convert_to_modbus_address(self, address, tag_type):
        """Convert tag address to proper Modbus address based on type"""
        try:
            addr = int(address)
            if tag_type == 'coil':
                return addr  # Coils start at 1
            elif tag_type == 'discrete_input':
                return addr  # Discrete inputs start at 10001
            elif tag_type == 'input_register':
                return addr  # Input registers start at 30001
            elif tag_type == 'holding_register':
                return addr  # Holding registers start at 40001
            else:
                return addr
        except (ValueError, TypeError):
            return address

    def _recv_all(self, sock):
        buffer = b''
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            buffer += chunk
            if b'\n' in chunk:
                break
        return buffer.decode('utf-8').strip() 