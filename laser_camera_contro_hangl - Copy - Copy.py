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
            total_wait_time = 3.0  # Total time to wait for complete response
            chunk_timeout = 0.5    # Timeout for each recv call
        else:
            total_wait_time = 2.0
            chunk_timeout = 0.5

        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(chunk_timeout)
            sock.connect((self.TCP_IP, self.TCP_PORT))
            sock.sendall(message)
            
            # Collect all responses within the total wait time
            start_time = time.time()
            all_responses = []
            
            while (time.time() - start_time) < total_wait_time:
                try:
                    # Wait for data with a short timeout
                    ready = select.select([sock], [], [], 0.1)
                    if ready[0]:
                        chunk = sock.recv(self.BUFFER_SIZE)
                        if chunk:
                            all_responses.append(chunk)
                        else:
                            break  # No more data
                    else:
                        # No data available, check if we should continue waiting
                        continue
                except socket.timeout:
                    # Timeout on individual recv, but continue waiting for total time
                    continue
                except Exception as e:
                    break
            
            if not all_responses:
                return False, "Timeout: No response from controller"
            
            # Combine all responses
            full_response = b''.join(all_responses).strip()
            
            # Process the response
            decoded = full_response.decode('ascii').strip()
            decoded = decoded.replace('\x00', '[NULL]')
            decoded = decoded.replace('\r', '[CR]')
            
            # For TRG commands, we want the actual data, not the TRG response
            if "TRG" in msg_text and "TRG" in decoded:
                # Extract the actual data part (after TRG response)
                lines = decoded.split('[CR]')
                actual_data_lines = []
                found_trg = False
                
                for line in lines:
                    if line == 'TRG':
                        found_trg = True
                        continue
                    if found_trg and line.strip():  # Get data after TRG
                        actual_data_lines.append(line)
                
                if actual_data_lines:
                    # Return the actual data
                    return True, '[CR]'.join(actual_data_lines)
                else:
                    # If no data found after TRG, return the full response
                    return True, decoded
            else:
                return True, decoded
                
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
            total_wait_time = 6.0
            chunk_timeout = 1.0
        elif "StartMarking" in msg_text:
            total_wait_time = 47.0
            chunk_timeout = 1.0
        else:
            total_wait_time = 3.0
            chunk_timeout = 0.5

        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(chunk_timeout)
            sock.connect((self.TCP_IP, self.TCP_PORT))
            sock.sendall(message)
            
            # Collect all responses within the total wait time
            start_time = time.time()
            all_responses = []
            
            while (time.time() - start_time) < total_wait_time:
                try:
                    ready = select.select([sock], [], [], 0.1)
                    if ready[0]:
                        chunk = sock.recv(self.BUFFER_SIZE)
                        if chunk:
                            all_responses.append(chunk)
                        else:
                            break
                    else:
                        continue
                except socket.timeout:
                    continue
                except Exception as e:
                    break
            
            if not all_responses:
                return False, "Timeout: No response from controller"
            
            # Combine all responses
            full_response = b''.join(all_responses)
            return True, full_response
                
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