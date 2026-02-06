from pymodbus.client import ModbusTcpClient
import socket
import time
import logging
from PyQt5.QtWidgets import QMessageBox
from PyQt5.QtCore import QCoreApplication

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger('ModbusIOUtil')

class ModbusIOUtil:
    def __init__(self, ip, port):
        self.ip = ip
        self.port = port
        self.client = None

    def _show_error_message(self, title, message):
        """Show error message in a message box"""
        try:
            # Ensure we have a QApplication instance
            app = QCoreApplication.instance()
            if app is None:
                app = QCoreApplication([])
            
            msg = QMessageBox()
            msg.setIcon(QMessageBox.Critical)
            msg.setWindowTitle(f"Modbus Error: {title}")
            msg.setText(message)
            msg.setStandardButtons(QMessageBox.Ok)
            msg.exec_()
        except Exception as e:
            logger.error(f"Failed to show error message: {e}")

    def _close_connection(self):
        """Safely close the existing connection if it exists"""
        if self.client is not None:
            try:
                self.client.close()
                logger.debug("Closed existing Modbus connection")
            except Exception as e:
                error_msg = f"Error closing connection: {e}"
                logger.warning(error_msg)
                self._show_error_message("Connection Error", error_msg)
            finally:
                self.client = None

    def connect(self, max_retries=5):
        """Establish a new connection with retry logic"""
        self._close_connection()
        
        for attempt in range(1, max_retries + 1):
            try:
                logger.info(f"Attempting to connect to Modbus server at {self.ip}:{self.port} (attempt {attempt}/{max_retries})")
                
                # Create new client with only supported parameters
                self.client = ModbusTcpClient(
                    host=self.ip,
                    port=self.port,
                    timeout=1,      # Shorter timeout for faster failure detection
                    retries=1,      # Fewer retries, we'll handle retries ourselves
                )
                
                # Connect to the server
                if not self.client.connect():
                    raise Exception("Failed to establish connection")
                
                # Test the connection with a simple read
                test = self.client.read_coils(0, 1, slave=1)
                if test.isError():
                    raise Exception(f"Test read failed: {test}")
                
                logger.info("Successfully connected and verified Modbus server")
                return True
                
            except Exception as e:
                error_msg = f"Connection attempt {attempt} failed: {e}"
                logger.error(error_msg)
                if attempt == max_retries:  # Only show message on final attempt
                    self._show_error_message("Connection Failed", 
                        f"Failed to connect to Modbus server at {self.ip}:{self.port}\n\n"
                        f"Error: {str(e)}\n\n"
                        f"Please check the connection and try again.")
                self._close_connection()
                
                # Don't wait on the last attempt
                if attempt < max_retries:
                    # Exponential backoff with jitter
                    wait_time = min(5, 0.5 * (2 ** attempt))  # Cap at 5 seconds
                    time.sleep(wait_time)
                
        final_error = f"Failed to connect after {max_retries} attempts"
        logger.error(final_error)
        self._show_error_message("Connection Failed", 
            f"Could not connect to Modbus server after {max_retries} attempts.\n\n"
            "Please check the following:\n"
            "1. The Modbus server is running\n"
            "2. The IP address and port are correct\n"
            "3. The network connection is stable")
        return False

    def _ensure_connected(self, force_reconnect=False):
        """Ensure we have a valid connection, reconnecting if necessary"""
        try:
            # If force_reconnect is True, close existing connection first
            if force_reconnect:
                logger.debug("Forcing reconnection...")
                self._close_connection()
            
            # If no client or socket is closed, try to reconnect
            if (self.client is None or 
                not hasattr(self.client, 'is_socket_open') or 
                not self.client.is_socket_open()):
                
                logger.warning("Connection lost or invalid, attempting to reconnect...")
                return self.connect()
            
            # Test the connection with a simple read (without timeout parameter)
            try:
                test = self.client.read_coils(0, 1, slave=1)
                if test.isError():
                    raise Exception(f"Modbus error: {test}")
                return True
                
            except Exception as e:
                logger.warning(f"Connection test failed: {e}")
                self._close_connection()
                return self.connect()
            
        except Exception as e:
            logger.error(f"Connection check failed: {e}")
            self._close_connection()
            return self.connect()

    def write_output(self, address, value, max_retries=3):
        """Write to a coil with retry logic"""
        last_error = None
        
        for attempt in range(1, max_retries + 1):
            try:
                # Force reconnection on first attempt to ensure fresh connection
                if not self._ensure_connected(force_reconnect=(attempt == 1)):
                    error_msg = f"Failed to establish connection for writing to coil {address}"
                    logger.error(error_msg)
                    if attempt == max_retries:
                        self._show_error_message("Write Failed", 
                            f"Could not write to coil {address}: No connection to Modbus server")
                    continue
                
                # Set timeout at client level (not per operation)
                self.client.timeout = 1.0
                rr = self.client.write_coil(address, value, slave=1)
                
                if not rr.isError():
                    logger.debug(f"Successfully wrote {value} to coil {address}")
                    return True
                    
                # If we got here, there was a Modbus protocol error
                error_msg = f"Modbus write error on attempt {attempt}: {rr}"
                logger.warning(error_msg)
                if attempt == max_retries:
                    self._show_error_message("Write Error", 
                        f"Failed to write to coil {address} after {max_retries} attempts.\n\n"
                        f"Error: {rr}\n\n"
                        "Please check the Modbus server logs for more details.")
                self._close_connection()
                
            except Exception as e:
                last_error = e
                error_msg = f"Exception writing to coil {address} (attempt {attempt}): {e}"
                logger.error(error_msg)
                if attempt == max_retries:
                    self._show_error_message("Write Exception", 
                        f"An error occurred while writing to coil {address}:\n\n"
                        f"{str(e)}\n\n"
                        "Please check the connection and try again.")
                self._close_connection()
                
            if attempt < max_retries:
                # Exponential backoff with jitter
                wait_time = min(1.0, 0.2 * (2 ** attempt))
                time.sleep(wait_time)
        
        final_error = f"Failed to write to coil {address} after {max_retries} attempts. Last error: {last_error}"
        logger.error(final_error)
        self._show_error_message("Write Failed", 
            f"Failed to write to coil {address}.\n\n"
            "Possible causes:\n"
            "1. The coil address might be invalid\n"
            "2. The Modbus server might be busy or not responding\n"
            "3. There might be a network issue")
        return False

    def read_input(self, address, max_retries=3):
        """Read from a coil with retry logic"""
        last_error = None
        
        for attempt in range(1, max_retries + 1):
            try:
                # Force reconnection on first attempt to ensure fresh connection
                if not self._ensure_connected(force_reconnect=(attempt == 1)):
                    error_msg = f"Failed to establish connection for reading coil {address}"
                    logger.error(error_msg)
                    if attempt == max_retries:
                        self._show_error_message("Read Failed", 
                            f"Could not read coil {address}: No connection to Modbus server")
                    continue
                
                # Set timeout at client level (not per operation)
                self.client.timeout = 1.0
                rr = self.client.read_coils(address, count=1, slave=1)
                
                if not rr.isError() and hasattr(rr, 'bits') and len(rr.bits) > 0:
                    return rr.bits[0]
                    
                # If we got here, there was a Modbus protocol error
                error_msg = f"Modbus read error on attempt {attempt}: {rr}"
                logger.warning(error_msg)
                if attempt == max_retries:
                    self._show_error_message("Read Error", 
                        f"Failed to read from coil {address} after {max_retries} attempts.\n\n"
                        f"Error: {rr}\n\n"
                        "Please check the Modbus server logs for more details.")
                self._close_connection()
                
            except Exception as e:
                last_error = e
                error_msg = f"Exception reading coil {address} (attempt {attempt}): {e}"
                logger.error(error_msg)
                if attempt == max_retries:
                    self._show_error_message("Read Exception", 
                        f"An error occurred while reading from coil {address}:\n\n"
                        f"{str(e)}\n\n"
                        "Please check the connection and try again.")
                self._close_connection()
                
            if attempt < max_retries:
                # Exponential backoff with jitter
                wait_time = min(1.0, 0.2 * (2 ** attempt))
                time.sleep(wait_time)
        
        final_error = f"Failed to read coil {address} after {max_retries} attempts. Last error: {last_error}"
        logger.error(final_error)
        self._show_error_message("Read Failed", 
            f"Failed to read from coil {address}.\n\n"
            "Possible causes:\n"
            "1. The coil address might be invalid\n"
            "2. The Modbus server might be busy or not responding\n"
            "3. There might be a network issue")
        return None

# Example usage
if __name__ == '__main__':
    # Example with logging configuration
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    modbus = ModbusIOUtil('127.0.0.1', 502)
    
    # Test connection
    if not modbus.connect():
        print("Failed to connect to Modbus server")
        exit(1)
    
    # Test read
    result = modbus.read_input(1)
    print('Input 1:', result)
    
    # Test write
    if modbus.write_output(2, True):
        print("Successfully wrote to coil 2")
    else:
        print("Failed to write to coil 2")