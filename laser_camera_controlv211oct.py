import socket
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import time
class KeyenceCameraController:
    def __init__(self, ip='192.168.0.11', port=8500):
        self.TCP_IP = ip
        self.TCP_PORT = port
        self.BUFFER_SIZE = 512
        self.RESPONSE_TIMEOUT = 2.0
        self.RECEIVE_DELAY = 1.0
        # self.commands = {
        #     '1': b"RX,Job=0011,BLK=000,CharacterString,BLK=001,CharacterString\r",
        #     '2': b"PW,1,002\r",
        #     '3': b"PW,1,001\r",
        #     '4': b"CSH\r",
        #     '5': b"PW,1,005\r",
        #     '6': b"PW,1,006\r"
        # }

    def add_command(self, key, command_str):
        self.commands[key] = command_str.encode() if isinstance(command_str, str) else command_str

    def delete_command(self, key):
        if key in self.commands:
            del self.commands[key]

    def list_commands(self):
        return list(self.commands.keys())

    def send_command(self, program):
        if not program :
            return False, b"Required program number not provided"
        # Dynamic delay for camera: TRG -> 3s, else 1s
        prog_str = program if isinstance(program, str) else program.decode(errors='ignore')
        upper_prog = prog_str.upper() if isinstance(prog_str, str) else str(prog_str).upper()
        receive_delay = 3.0 if 'TRG' in upper_prog else 1.0
        return self._send_raw(program.encode() if isinstance(program, str) else program, receive_delay)

    def _send_raw(self, message, receive_delay=None):
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            # Compute adaptive max timeout based on expected program type
            delay = self.RECEIVE_DELAY if receive_delay is None else receive_delay
            max_timeout = max(self.RESPONSE_TIMEOUT, delay + 1.0)
            sock.settimeout(0.3)  # small per-recv timeout for responsiveness
            sock.connect((self.TCP_IP, self.TCP_PORT))
            # sock.send(message)
            sock.sendall(message)
            # Receive until CR seen or idle/max timeout
            start = time.monotonic()
            last_data_time = start
            buf = bytearray()
            while True:
                try:
                    chunk = sock.recv(self.BUFFER_SIZE)
                    if chunk:
                        buf.extend(chunk)
                        last_data_time = time.monotonic()
                        # Stop if CR (carriage return) terminator present
                        if b"\r" in buf:
                            break
                    else:
                        # Peer closed connection
                        break
                except socket.timeout:
                    pass
                now = time.monotonic()
                if now - last_data_time > 0.4:  # idle timeout
                    break
                if now - start > max_timeout:   # overall cap
                    break
            response = bytes(buf).strip()
            decoded = response.decode('ascii').strip()
            decoded = decoded.replace('\x00', '[NULL]')
            decoded = decoded.replace('\r', '[CR]')
            return True, decoded
        except socket.timeout:
            return False, b"Timeout: No response from controller"
        except ConnectionRefusedError:
            return False, b"Error: Connection refused"
        except Exception as e:
            return False, f"Error: {str(e)}".encode()
        finally:
            if sock:
                sock.close()

class LaserMarkerController:
    def __init__(self, ip='192.168.0.20', port=50002):
        self.TCP_IP = ip
        self.TCP_PORT = port
        self.BUFFER_SIZE = 512
        self.RESPONSE_TIMEOUT = 3.0
        self.commands = {}
        self.RECEIVE_DELAY = 1.0

    def add_command(self, key, command_str):
        self.commands[key] = command_str.encode() if isinstance(command_str, str) else command_str

    def delete_command(self, key):
        if key in self.commands:
            del self.commands[key]

    def list_commands(self):
        return list(self.commands.keys())

    def send_command(self, program):
        if program not in self.commands:
            return False, b"Invalid program number"
        message = self.commands[program]
        try:
            msg_text = message.decode('ascii', errors='ignore').upper()
        except Exception:
            msg_text = str(message).upper()
        is_wx_job = msg_text.startswith('WX') and 'JOBNO' in msg_text
        receive_delay = 4.5 if is_wx_job else 1.0
        return self._send_raw(message, receive_delay)

    def _send_raw(self, message, receive_delay=None):
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            delay = self.RECEIVE_DELAY if receive_delay is None else receive_delay
            max_timeout = max(self.RESPONSE_TIMEOUT, delay + 1.0)
            sock.settimeout(0.3)
            sock.connect((self.TCP_IP, self.TCP_PORT))
            sock.sendall(message)
            # Receive until CR or idle/max timeout
            start = time.monotonic()
            last_data_time = start
            buf = bytearray()
            while True:
                try:
                    chunk = sock.recv(self.BUFFER_SIZE)
                    if chunk:
                        buf.extend(chunk)
                        last_data_time = time.monotonic()
                        if b"\r" in buf:
                            break
                    else:
                        break
                except socket.timeout:
                    pass
                now = time.monotonic()
                if now - last_data_time > 0.4:
                    break
                if now - start > max_timeout:
                    break
            return True, bytes(buf)
        except socket.timeout:
            return False, b"Timeout: No response from controller"
        except ConnectionRefusedError:
            return False, b"Error: Connection refused"
        except Exception as e:
            return False, f"Error: {str(e)}".encode()
        finally:
            if sock:
                sock.close()
        
class CameraControlUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Keyence Camera Controller")
        self.geometry("500x400")
        self.camera = KeyenceCameraController()
        self.create_widgets()
    
    def create_widgets(self):
        conn_frame = ttk.Frame(self)
        conn_frame.pack(fill=tk.X, padx=10, pady=5)
        ttk.Label(conn_frame, text="IP:").grid(row=0, column=0)
        self.ip_entry = ttk.Entry(conn_frame, width=15)
        self.ip_entry.insert(0, self.camera.TCP_IP)
        self.ip_entry.grid(row=0, column=1)
        ttk.Label(conn_frame, text="Port:").grid(row=0, column=2)
        self.port_entry = ttk.Entry(conn_frame, width=6)
        self.port_entry.insert(0, str(self.camera.TCP_PORT))
        self.port_entry.grid(row=0, column=3)
        btn_frame = ttk.Frame(self)
        btn_frame.pack(pady=10)
        for i in range(1, 7):
            btn = ttk.Button(
                btn_frame,
                text=f"Program {i}",
                command=lambda num=i: self.send_program(str(num)),
                width=8
            )
            btn.pack(side=tk.LEFT, padx=2)
        self.log_text = scrolledtext.ScrolledText(
            self,
            width=55,
            height=12,
            state='disabled'
        )
        self.log_text.pack(pady=5, padx=10, fill=tk.BOTH, expand=True)
        self.status_var = tk.StringVar()
        self.status_var.set("Ready")
        ttk.Label(
            self,
            textvariable=self.status_var,
            relief=tk.SUNKEN
        ).pack(fill=tk.X, padx=10, pady=5)
    
    def log_message(self, message):
        self.log_text.config(state='normal')
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state='disabled')
    
    def send_program(self, program_num):
        def execute_command():
            self.camera.TCP_IP = self.ip_entry.get()
            try:
                self.camera.TCP_PORT = int(self.port_entry.get())
            except ValueError:
                messagebox.showerror("Error", "Invalid port number")
                return
            self.status_var.set(f"Sending Program {program_num}...")
            self.log_message(f"→ Sending: {self.camera.commands.get(program_num, b'')} ")
            success, response = self.camera.send_command(program_num)
            if success:
                self.log_message(f"← Received: {response.decode().strip()}")
                self.status_var.set(f"Program {program_num} successful")
            else:
                self.log_message(f"! Error: {response.decode()}")
                self.status_var.set(f"Program {program_num} failed")
        threading.Thread(target=execute_command, daemon=True).start()