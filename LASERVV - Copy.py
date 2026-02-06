import socket
import threading
import time
import select

class KeyenceCameraController:
    def __init__(self, ip='192.168.0.11', port=8500):
        self.TCP_IP = ip
        self.TCP_PORT = port
        self.BUFFER_SIZE = 512
        self.RESPONSE_TIMEOUT = 2.0
        self.RECEIVE_DELAY = 1.5

    def send_command(self, program):
        if not program:
            return False, "Required program number not provided"
        return self._send_raw(program.encode() if isinstance(program, str) else program)

    def _send_raw(self, message):
        msg_text = str(message).upper()
        
        # Set appropriate delay based on command type
        if "TRG" in msg_text:
            receive_delay = 1.5
        else:
            receive_delay = 1.0

        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(self.RESPONSE_TIMEOUT)
            sock.connect((self.TCP_IP, self.TCP_PORT))
            sock.sendall(message)
            
            # Non-blocking wait with select instead of time.sleep
            ready = select.select([sock], [], [], receive_delay)
            if ready[0]:
                response = sock.recv(self.BUFFER_SIZE)
                response = response.strip()
                decoded = response.decode('ascii').strip()
                decoded = decoded.replace('\x00', '[NULL]')
                decoded = decoded.replace('\r', '[CR]')
                return True, decoded
            else:
                return False, "Timeout: No response after waiting"
                
        except socket.timeout:
            return False, "Timeout: No response from controller"
        except ConnectionRefusedError:
            return False, "Error: Connection refused"
        except Exception as e:
            return False, f"Error: {str(e)}"
        finally:
            if sock:
                sock.close()

    def send_command_async(self, program, callback=None):
        """Non-blocking version that runs in a thread"""
        def execute():
            success, response = self.send_command(program)
            if callback:
                callback(success, response)
        
        thread = threading.Thread(target=execute, daemon=True)
        thread.start()

class LaserMarkerController:
    def __init__(self, ip='192.168.0.20', port=50002):
        self.TCP_IP = ip
        self.TCP_PORT = port
        self.BUFFER_SIZE = 512
        self.RESPONSE_TIMEOUT = 3.0
        self.commands = {}

    def add_command(self, key, command_str):
        self.commands[key] = command_str.encode() if isinstance(command_str, str) else command_str

    def delete_command(self, key):
        if key in self.commands:
            del self.commands[key]

    def list_commands(self):
        return list(self.commands.keys())

    def send_command(self, program):
        if program not in self.commands:
            return False, "Invalid program number"
        return self._send_raw(self.commands[program])

    def _send_raw(self, message):
        msg_text = str(message).upper()
        
        # Set appropriate delay based on command type
        if "WX,JobNo" in msg_text:
            receive_delay = 4.0
        elif "StartMarking" in msg_text:
            receive_delay = 45.0
        else:
            receive_delay = 2.5

        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(self.RESPONSE_TIMEOUT)
            sock.connect((self.TCP_IP, self.TCP_PORT))
            sock.sendall(message)
            
            # Non-blocking wait with select
            ready = select.select([sock], [], [], receive_delay)
            if ready[0]:
                response = sock.recv(self.BUFFER_SIZE)
                return True, response
            else:
                return False, "Timeout: No response after waiting"
                
        except socket.timeout:
            return False, "Timeout: No response from controller"
        except ConnectionRefusedError:
            return False, "Error: Connection refused"
        except Exception as e:
            return False, f"Error: {str(e)}"
        finally:
            if sock:
                sock.close()

    def send_command_async(self, program, callback=None):
        """Non-blocking version that runs in a thread"""
        def execute():
            success, response = self.send_command(program)
            if callback:
                callback(success, response)
        
        thread = threading.Thread(target=execute, daemon=True)
        thread.start()