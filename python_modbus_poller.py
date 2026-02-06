import socket
import struct
import time
import threading
import sys
import traceback
from tags import TagManager
import datetime
from pymodbus.client import ModbusTcpClient

class PythonModbusPoller:
    """Pure Python Modbus TCP poller implementation"""
    
    def __init__(self, ip, port, tag_manager, poll_interval=0.2, ui_logger=None, status_callback=None):
        self.ip = ip
        self.port = port
        self.tag_manager = tag_manager
        self.poll_interval = poll_interval
        self._stop = False
        self._thread = None
        self.socket = None
        self.transaction_id = 0
        self.ui_logger = ui_logger
        self.last_poll_ok = False
        self.last_poll_time = None
        self.last_poll_error = None
        self.client = None
        self.status_callback = status_callback
        self.client_lock = threading.Lock()  # ADDED: Thread lock for shared access
        
    def start(self):
        """Start polling in a separate thread"""
        if self._thread is None or not self._thread.is_alive():
            self._stop = False
            self._thread = threading.Thread(target=self._poll_loop, daemon=True)
            self._thread.start()
            
    def stop(self):
        """Stop polling"""
        self._stop = True
        if self.socket:
            try:
                self.socket.close()
            except:
                pass
        if self.client:
            try:
                self.client.close()
            except:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
            
    def _poll_loop(self):
        print(f"[DEBUG] PythonModbusPoller._poll_loop starting for {self.ip}:{self.port}")
        while not self._stop:
            try:
                # Attempt to connect if not already connected
                if self.client is None or not self.client.is_socket_open():
                    print(f"[DEBUG] Attempting to connect to Modbus device at {self.ip}:{self.port}")
                    if self.client:
                        try:
                            self.client.close()
                        except:
                            pass
                    self.client = ModbusTcpClient(self.ip, port=self.port, timeout=2)
                    connected = self.client.connect()
                    # Enable TCP keepalive (best-effort) after successful connect
                    try:
                        if connected and getattr(self.client, 'socket', None):
                            self._enable_keepalive(self.client.socket)
                    except Exception:
                        pass
                    print(f"[DEBUG] Modbus client connect() returned: {connected}")
                    
                    if not connected:
                        print(f"[DEBUG] Failed to connect to Modbus device")
                        self.last_poll_error = "Connection failed"
                        if self.ui_logger:
                            self.ui_logger(f"Modbus: Connection failed to {self.ip}:{self.port}")
                        if self.status_callback:
                            self.status_callback("Error: Connection failed", "error")
                        # Aggressive reconnect to approximate 'never disconnect'
                        time.sleep(0.5)
                        continue
                # If connection is successful, start the polling cycle
                if self.client and self.client.is_socket_open():
                    print(f"[DEBUG] Modbus client is connected. Polling...")
                    poll_status, poll_message = self.poll_once_with_status()
                    if self.status_callback:
                        if poll_status == "ok":
                            self.status_callback("Polling OK", "ok")
                        elif poll_status == "warning":
                            self.status_callback(poll_message, "warning")
                        elif poll_status == "error":
                            self.status_callback(poll_message, "error")
                else:
                    print(f"[DEBUG] Modbus client not connected. Waiting before retrying.")
                    self.last_poll_error = "Client not connected."
                    if self.ui_logger:
                        self.ui_logger(f"Modbus: {self.last_poll_error}")
                    if self.status_callback:
                        self.status_callback("Error: Client not connected", "error")
                    # Aggressive reconnect cadence
                    time.sleep(0.5)
                    continue # Skip to the next loop iteration to retry connection
                time.sleep(self.poll_interval)
            except Exception as e:
                error_msg = f"FATAL ERROR in Python Modbus poller thread: {e}"
                print(f"[DEBUG] {error_msg}")
                self.last_poll_error = str(e)
                if self.ui_logger:
                    self.ui_logger(f"Modbus: {error_msg}")
                if self.status_callback:
                    self.status_callback(f"Error: {self.last_poll_error}", "error")
                traceback.print_exc(file=sys.stderr)
                sys.stderr.flush()
                # Clean up the client and set tags to None to show failure state
                if self.client:
                    try:
                        self.client.close()
                    except:
                        pass
                self.client = None
                #for tag in self.tag_manager.tags:
                    #self.tag_manager.set_value(tag['address'], None)
                # Wait longer after a fatal error before trying to restart the loop
                time.sleep(5)
        # Final cleanup when the loop is stopped
        if self.client:
            try:
                self.client.close()
            except:
                pass
                
    def poll_once(self):
        print(f"[DEBUG] poll_once: polling tags: {[tag['address'] for tag in self.tag_manager.tags]}")
        if not self.tag_manager.tags:
            return
        try:
            # Group tags by type for efficient polling
            coils = []
            discrete_inputs = []
            input_registers = []
            holding_registers = []
            for tag in self.tag_manager.tags:
                address = self._convert_to_modbus_address(tag['address'], tag['type'])
                ttype = tag['type']
                if ttype == 'coil':
                    coils.append((tag, address))
                elif ttype == 'discrete_input':
                    discrete_inputs.append((tag, address))
                elif ttype == 'input_register':
                    input_registers.append((tag, address))
                elif ttype == 'holding_register':
                    holding_registers.append((tag, address))
            # Raise if any poll fails
            if coils and not self._poll_coils(coils):
                raise Exception("Failed to poll coils (connection lost or error)")
            if discrete_inputs and not self._poll_discrete_inputs(discrete_inputs):
                raise Exception("Failed to poll discrete inputs (connection lost or error)")
            if input_registers and not self._poll_input_registers(input_registers):
                raise Exception("Failed to poll input registers (connection lost or error)")
            if holding_registers and not self._poll_holding_registers(holding_registers):
                raise Exception("Failed to poll holding registers (connection lost eeor error)")
            # Poll succeeded
            self.last_poll_ok = True
            self.last_poll_time = datetime.datetime.now()
            self.last_poll_error = None
        except Exception as e:
            self.last_poll_ok = False
            self.last_poll_time = datetime.datetime.now()
            self.last_poll_error = str(e)
            if self.ui_logger:
                self.ui_logger(f"Modbus: {e}")
            raise  # Propagate to unified poller
                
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
                
    def _poll_coils(self, coils):
        batches = self._group_consecutive_addresses(coils)
        for batch in batches:
            if len(batch) == 1:
                tag, addr = batch[0]
                value = self._read_single_coil(addr)
                if value is None:
                    return False
                self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), value)
                # print(f"[DEBUG] Set tag {tag['address']} to value {value}")
            else:
                start_addr = batch[0][1]
                count = len(batch)
                values = self._read_multiple_coils(start_addr, count)
                if values is None:
                    return False
                for i, (tag, addr) in enumerate(batch):
                    if i < len(values):
                        self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), values[i])
                        # print(f"[DEBUG] Set tag {tag['address']} to value {values[i]}")
                    else:
                        self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), None)
        return True
        
    def _poll_discrete_inputs(self, discrete_inputs):
        batches = self._group_consecutive_addresses(discrete_inputs)
        for batch in batches:
            if len(batch) == 1:
                tag, addr = batch[0]
                value = self._read_single_discrete_input(addr)
                if value is None:
                    return False
                self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), value)
                # print(f"[DEBUG] Set tag {tag['address']} to value {value}")
            else:
                start_addr = batch[0][1]
                count = len(batch)
                values = self._read_multiple_discrete_inputs(start_addr, count)
                if values is None:
                    return False
                for i, (tag, addr) in enumerate(batch):
                    if i < len(values):
                        self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), values[i])
                        # print(f"[DEBUG] Set tag {tag['address']} to value {values[i]}")
                    else:
                        self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), None)
        return True
        
    def _poll_input_registers(self, input_registers):
        batches = self._group_consecutive_addresses(input_registers)
        for batch in batches:
            if len(batch) == 1:
                tag, addr = batch[0]
                value = self._read_single_input_register(addr)
                if value is None:
                    return False
                self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), value)
                # print(f"[DEBUG] Set tag {tag['address']} to value {value}")
            else:
                start_addr = batch[0][1]
                count = len(batch)
                values = self._read_multiple_input_registers(start_addr, count)
                if values is None:
                    return False
                for i, (tag, addr) in enumerate(batch):
                    if i < len(values):
                        self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), values[i])
                        # print(f"[DEBUG] Set tag {tag['address']} to value {values[i]}")
                    else:
                        self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), None)
        return True
        
    def _poll_holding_registers(self, holding_registers):
        batches = self._group_consecutive_addresses(holding_registers)
        for batch in batches:
            if len(batch) == 1:
                tag, addr = batch[0]
                value = self._read_single_holding_register(addr)
                if value is None:
                    return False
                self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), value)
                # print(f"[DEBUG] Set tag {tag['address']} to value {value}")
            else:
                start_addr = batch[0][1]
                count = len(batch)
                values = self._read_multiple_holding_registers(start_addr, count)
                if values is None:
                    return False
                for i, (tag, addr) in enumerate(batch):
                    if i < len(values):
                        pass
                        self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), values[i])
                        # print(f"[DEBUG] Set tag {tag['address']} to value {values[i]}")
                    else:
                        pass
                        self.tag_manager.set_value_typed(tag['address'], tag.get('type'), tag.get('device'), None)
        return True
        
    def _group_consecutive_addresses(self, items):
        """Group items with consecutive addresses for batch reading"""
        if not items:
            return []
        # Sort by address (always int)
        sorted_items = sorted(items, key=lambda x: x[1])
        batches = []
        current_batch = [sorted_items[0]]
        for i in range(1, len(sorted_items)):
            current_addr = sorted_items[i-1][1]
            next_addr = sorted_items[i][1]
            # Check if addresses are consecutive and batch size is reasonable
            if next_addr == current_addr + 1 and len(current_batch) < 125:  # Modbus limit
                current_batch.append(sorted_items[i])
            else:
                batches.append(current_batch)
                current_batch = [sorted_items[i]]
        batches.append(current_batch)
        return batches
        

    def _ensure_connected(self):
        """Ensure we have a working Modbus connection."""
        if self.client is None or not self.client.is_socket_open():
            try:
                from pymodbus.client import ModbusTcpClient
                self.client = ModbusTcpClient(host=self.ip, port=self.port, timeout=2)
                ok = self.client.connect()
                # Enable keepalive on new socket
                try:
                    if ok and getattr(self.client, 'socket', None):
                        self._enable_keepalive(self.client.socket)
                except Exception:
                    pass
                return ok
            except Exception as e:
                print(f"[ModbusPoller] Connection error: {e}")
                return False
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
                print("[ModbusPoller] Successfully closed Modbus connection")
                return True
            return True
        except Exception as e:
            error_msg = f"Error closing Modbus connection: {e}"
            print(f"[ERROR] {error_msg}")
            return False
        finally:
            self.client = None
            
    def _read_single_coil(self, address):
        """Read a single coil with connection handling."""
        if not self._ensure_connected():
            print(f"[ModbusPoller] Not connected, cannot read coil {address}")
            return None
        
        try:
            # Use lock for thread safety when sharing connection
            with self.client_lock:
                rr = self._safe_modbus_call(self.client.read_coils, address=address, count=1, slave=1)
            if rr.isError():
                print(f"[ModbusPoller] Coil read error at address {address}: {rr}")
                return None
            return rr.bits[0]
        except Exception as e:
            print(f"[ModbusPoller] Exception reading coil at address {address}: {e}")
            self._close_connection()
            return None
        
    def _read_multiple_coils(self, start_address, count):
        """Read multiple coils with connection handling."""
        if not self._ensure_connected():
            print(f"[ModbusPoller] Not connected, cannot read multiple coils at {start_address}")
            return None
        
        try:
            # Use lock for thread safety when sharing connection
            with self.client_lock:
                rr = self._safe_modbus_call(self.client.read_coils, address=start_address, count=count)
            if rr.isError():
                print(f"[ModbusPoller] Multiple coil read error at {start_address}: {rr}")
                return None
            return rr.bits
        except Exception as e:
            print(f"[ModbusPoller] Exception reading multiple coils at {start_address}: {e}")
            self._close_connection()
            return None
        
    def _read_single_discrete_input(self, address):
        """Read a single discrete input with connection handling."""
        if not self._ensure_connected():
            print(f"[ModbusPoller] Not connected, cannot read discrete input at {address}")
            return None
        
        try:
            # Use lock for thread safety when sharing connection
            with self.client_lock:
                rr = self._safe_modbus_call(self.client.read_discrete_inputs, address=address, count=1)
            if rr.isError():
                print(f"[ModbusPoller] Discrete input read error at {address}: {rr}")
                return None
            return rr.bits[0] if rr.bits else None
        except Exception as e:
            print(f"[ModbusPoller] Exception reading discrete input at {address}: {e}")
            self._close_connection()
            return None
        
    def _read_multiple_discrete_inputs(self, start_address, count):
        """Read multiple discrete inputs with connection handling."""
        if not self._ensure_connected():
            print(f"[ModbusPoller] Not connected, cannot read multiple discrete inputs at {start_address}")
            return None
        
        try:
            # Use lock for thread safety when sharing connection
            with self.client_lock:
                rr = self._safe_modbus_call(self.client.read_discrete_inputs, address=start_address, count=count)
            if rr.isError():
                print(f"[ModbusPoller] Multiple discrete inputs read error at {start_address}: {rr}")
                return None
            return rr.bits
        except Exception as e:
            print(f"[ModbusPoller] Exception reading multiple discrete inputs at {start_address}: {e}")
            self._close_connection()
            return None
        
    def _read_single_input_register(self, address):
        """Read a single input register with connection handling."""
        if not self._ensure_connected():
            print(f"[ModbusPoller] Not connected, cannot read input register at {address}")
            return None
        
        try:
            # Use lock for thread safety when sharing connection
            with self.client_lock:
                rr = self._safe_modbus_call(self.client.read_input_registers, address=address, count=1)
            if rr.isError():
                print(f"[ModbusPoller] Input register read error at {address}: {rr}")
                return None
            return rr.registers[0] if rr.registers else None
        except Exception as e:
            print(f"[ModbusPoller] Exception reading input register at {address}: {e}")
            self._close_connection()
            return None
        
    def _read_multiple_input_registers(self, start_address, count):
        """Read multiple input registers with connection handling."""
        if not self._ensure_connected():
            print(f"[ModbusPoller] Not connected, cannot read multiple input registers at {start_address}")
            return None
        
        try:
            # Use lock for thread safety when sharing connection
            with self.client_lock:
                rr = self._safe_modbus_call(self.client.read_input_registers, address=start_address, count=count)
            if rr.isError():
                print(f"[ModbusPoller] Multiple input registers read error at {start_address}: {rr}")
                return None
            return rr.registers
        except Exception as e:
            print(f"[ModbusPoller] Exception reading multiple input registers at {start_address}: {e}")
            self._close_connection()
            return None
        
    def _read_single_holding_register(self, address):
        """Read a single holding register with connection handling."""
        if not self._ensure_connected():
            print(f"[ModbusPoller] Not connected, cannot read holding register at {address}")
            return None
        
        try:
            # Use lock for thread safety when sharing connection
            with self.client_lock:
                rr = self._safe_modbus_call(self.client.read_holding_registers, address=address, count=1)
            if rr.isError():
                print(f"[ModbusPoller] Holding register read error at {address}: {rr}")
                return None
            return rr.registers[0] if rr.registers else None
        except Exception as e:
            print(f"[ModbusPoller] Exception reading holding register at {address}: {e}")
            self._close_connection()
            return None
        
    def _read_multiple_holding_registers(self, start_address, count):
        """Read multiple holding registers with connection handling."""
        if not self._ensure_connected():
            print(f"[ModbusPoller] Not connected, cannot read multiple holding registers at {start_address}")
            return None
        
        try:
            # Use lock for thread safety when sharing connection
            with self.client_lock:
                rr = self._safe_modbus_call(self.client.read_holding_registers, address=start_address, count=count)
            if rr.isError():
                print(f"[ModbusPoller] Multiple holding registers read error at {start_address}: {rr}")
                return None
            return rr.registers
        except Exception as e:
            print(f"[ModbusPoller] Exception reading multiple holding registers at {start_address}: {e}")
            self._close_connection()
            return None

    def get_polling_health(self):
        status = "Polling OK" if self.last_poll_ok else (f"Error: {self.last_poll_error}" if self.last_poll_error else "No Response")
        return {
            'ok': self.last_poll_ok,
            'last_poll_time': self.last_poll_time,
            'last_poll_error': self.last_poll_error,
            'status': status
        }

    # --- Keepalive and safe-call helpers ---
    def _enable_keepalive(self, sock, idle_ms=30000, interval_ms=5000, count=5):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            if sys.platform.startswith('win'):
                # Windows SIO_KEEPALIVE_VALS: (onoff, time(ms), interval(ms))
                SIO_KEEPALIVE_VALS = 0x98000004
                vals = struct.pack('=III', 1, int(idle_ms), int(interval_ms))
                sock.ioctl(SIO_KEEPALIVE_VALS, vals)
            else:
                TCP_KEEPIDLE = getattr(socket, 'TCP_KEEPIDLE', None)
                TCP_KEEPINTVL = getattr(socket, 'TCP_KEEPINTVL', None)
                TCP_KEEPCNT = getattr(socket, 'TCP_KEEPCNT', None)
                if TCP_KEEPIDLE is not None:
                    sock.setsockopt(socket.IPPROTO_TCP, TCP_KEEPIDLE, int(idle_ms // 1000))
                if TCP_KEEPINTVL is not None:
                    sock.setsockopt(socket.IPPROTO_TCP, TCP_KEEPINTVL, int(interval_ms // 1000))
                if TCP_KEEPCNT is not None:
                    sock.setsockopt(socket.IPPROTO_TCP, TCP_KEEPCNT, int(count))
        except Exception:
            pass

    def _safe_modbus_call(self, func, *args, **kwargs):
        """Call a Modbus function; on 10054/ECONNRESET/timeout, reconnect and retry once."""
        import errno
        attempts = 0
        last_err = None
        while attempts < 2:
            attempts += 1
            try:
                rr = func(*args, **kwargs)
                if rr is None:
                    raise Exception('modbus_none')
                return rr
            except Exception as e:
                last_err = e
                win_err = getattr(e, 'winerror', None)
                err_no = getattr(e, 'errno', None)
                is_reset = (win_err == 10054) or (err_no == errno.ECONNRESET)
                is_timeout = 'timed out' in str(e).lower()
                # Attempt reconnect on first failure
                if attempts == 1 and (is_reset or is_timeout):
                    try:
                        self._close_connection()
                    except Exception:
                        pass
                    # small backoff (faster to recover)
                    time.sleep(0.2)
                    # reconnect
                    if not self._ensure_connected():
                        continue
                    # Re-apply keepalive if possible
                    try:
                        if getattr(self.client, 'socket', None):
                            self._enable_keepalive(self.client.socket)
                    except Exception:
                        pass
                    continue
                # Give up
                raise last_err

    def poll_once_with_status(self):
        """
        Poll once and return (status, message):
        status: "ok", "warning", or "error"
        message: status message
        """
        if not self.tag_manager.tags:
            return ("ok", "No tags to poll")
        # Check connection first
        if not self.client or not self.client.is_socket_open():
            return ("error", "Error: Modbus connection lost")
        try:
            coils = []
            discrete_inputs = []
            input_registers = []
            holding_registers = []
            for tag in self.tag_manager.tags:
                address = self._convert_to_modbus_address(tag['address'], tag['type'])
                ttype = tag['type']
                if ttype == 'coil':
                    coils.append((tag, address))
                elif ttype == 'discrete_input':
                    discrete_inputs.append((tag, address))
                elif ttype == 'input_register':
                    input_registers.append((tag, address))
                elif ttype == 'holding_register':
                    holding_registers.append((tag, address))
            warnings = []
            # Only treat as error if connection is lost, not if polling fails for unused types
            if coils and not self._poll_coils(coils):
                warnings.append("Warning: Failed to poll coils")
            if discrete_inputs and not self._poll_discrete_inputs(discrete_inputs):
                warnings.append("Warning: Failed to poll discrete inputs")
            if input_registers and not self._poll_input_registers(input_registers):
                return ("error", "Error: Failed to poll input registers (connection lost or error)")
            if holding_registers and not self._poll_holding_registers(holding_registers):
                return ("error", "Error: Failed to poll holding registers (connection lost or error)")
            self.last_poll_ok = True
            self.last_poll_time = datetime.datetime.now()
            self.last_poll_error = None
            if warnings:
                return ("warning", "; ".join(warnings))
            return ("ok", "Polling OK")
        except Exception as e:
            self.last_poll_ok = False
            self.last_poll_time = datetime.datetime.now()
            self.last_poll_error = str(e)
            if self.ui_logger:
                self.ui_logger(f"Modbus: {e}")
            return ("error", f"Error: {e}")