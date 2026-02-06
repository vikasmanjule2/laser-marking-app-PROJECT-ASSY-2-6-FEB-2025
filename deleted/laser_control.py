import threading
import time
import socket
import win32com.client
import pythoncom

class LaserControl:
    """
    Control the laser marking machine either via ActiveX or socket.
    """

    def __init__(self, laser_ip='192.168.1.100', laser_port=8500, use_socket=False):
        self.laser_ip = laser_ip
        self.laser_port = laser_port
        self.use_socket = use_socket

        self.laser_socket = None
        self.laser_activex = None
        self.marking_in_progress = False
        self.monitor_thread = None
        self._stop_monitor = threading.Event()

    def connect(self):
        """
        Connects to the laser marking machine via the selected interface.
        Returns True if connected successfully, False otherwise.
        """
        if self.use_socket:
            return self._connect_socket()
        else:
            return self._connect_activex()

    def _connect_socket(self):
        try:
            self.laser_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.laser_socket.connect((self.laser_ip, self.laser_port))
            self.laser_socket.settimeout(2.0)
            # Test connection with a simple command, if supported
            self.laser_socket.sendall(b"TEST\n")
            response = self.laser_socket.recv(1024).decode().strip()
            if response == "OK":
                return True
            else:
                self.laser_socket.close()
                self.laser_socket = None
                return False
        except Exception as e:
            if self.laser_socket:
                self.laser_socket.close()
                self.laser_socket = None
            return False

    def _connect_activex(self):
        try:
            pythoncom.CoInitialize()
            # ProgID according to PDF uses "MBActX.MBActXCtrl.1" or similar
            self.laser_activex = win32com.client.Dispatch("MBPLib3.MBPLib3Ctrl")
            # Init with model from PDF: MARKINGUNIT_MDX2000 = 0
            MARKINGUNIT_MDX2000 = 0
            self.laser_activex.InitMBActX(MARKINGUNIT_MDX2000)
            # Set blocking communication to True for sync
            self.laser_activex.IsBlockingCommunication = True
            return True
        except Exception as e:
            self.laser_activex = None
            return False

    def disconnect(self):
        """
        Disconnects from the laser marking machine.
        """
        self.stop_marking()
        if self.use_socket:
            if self.laser_socket:
                try:
                    self.laser_socket.sendall(b"DISCONNECT\n")
                    self.laser_socket.close()
                except:
                    pass
                self.laser_socket = None
        else:
            if self.laser_activex:
                # No explicit disconnect method in PDF but releasing object
                self.laser_activex = None

    def send_command(self, command):
        """
        Send a raw command via socket.
        """
        if self.laser_socket:
            try:
                self.laser_socket.sendall(command.encode())
                return True
            except Exception:
                return False
        return False

    def start_marking(self, text="DefaultText", power=70.0, speed=5):
        """
        Start laser marking with given text, power (percentage), and speed.
        """
        if self.marking_in_progress:
            return False

        if self.use_socket:
            # Format command according to the example in your code and PDF
            command = f"MARK TEXT='{text}' POWER={power} SPEED={speed}\n"
            if self.send_command(command):
                self.marking_in_progress = True
                self._stop_monitor.clear()
                self.monitor_thread = threading.Thread(target=self._monitor_marking_socket, daemon=True)
                self.monitor_thread.start()
                return True
            return False
        else:
            try:
                # Using MBActX.OPERATION.StartMarking and setting the character string
                JobNo = 0
                BlockNo = 0
                # Begin operation context for editing if needed
                self.laser_activex.Context = 0  # CONTEXT_EDITING
                if not self.laser_activex.Block(BlockNo).IsEditable:
                    return False
                # Set marking text
                self.laser_activex.Operation.SetCharString2(JobNo, BlockNo, text)
                # Set common parameters through CommonBlock or per block
                # Laser power
                self.laser_activex.Block(BlockNo).IsLaserPowerBlockCommon = False
                self.laser_activex.Block(BlockNo).LaserPower = float(power)
                # Scan speed
                self.laser_activex.Block(BlockNo).IsScanSpeedBlockCommon = False
                self.laser_activex.Block(BlockNo).ScanSpeed = int(speed)
                # Start marking synchronous
                self.laser_activex.Context = 1  # CONTEXT_CONTROLLER for operation
                self.laser_activex.Operation.StartMarking2(True)
                self.marking_in_progress = True
                self._stop_monitor.clear()
                self.monitor_thread = threading.Thread(target=self._monitor_marking_activex, daemon=True)
                self.monitor_thread.start()
                return True
            except Exception as e:
                return False

    def stop_marking(self):
        """
        Stop ongoing marking.
        """
        if not self.marking_in_progress:
            return False

        if self.use_socket:
            if self.send_command("STOP\n"):
                self.marking_in_progress = False
                self._stop_monitor.set()
                if self.monitor_thread:
                    self.monitor_thread.join(timeout=1)
                return True
            return False
        else:
            try:
                if self.laser_activex:
                    self.laser_activex.Operation.StopMarking()
                self.marking_in_progress = False
                self._stop_monitor.set()
                if self.monitor_thread:
                    self.monitor_thread.join(timeout=1)
                return True
            except Exception:
                return False

    def _monitor_marking_socket(self):
        """
        Monitor marking status via socket
        """
        try:
            while not self._stop_monitor.is_set() and self.laser_socket:
                self.send_command("STATUS\n")
                response = self.laser_socket.recv(1024).decode().strip()
                if response == "COMPLETE":
                    self.marking_in_progress = False
                    break
                if response == "ERROR":
                    self.marking_in_progress = False
                    break
                time.sleep(0.5)
        except Exception:
            self.marking_in_progress = False

    def _monitor_marking_activex(self):
        """
        Monitor marking status via ActiveX result polling
        """
        try:
            while not self._stop_monitor.is_set() and self.laser_activex:
                # Poll marking status via IsMarking property
                is_marking = self.laser_activex.Operation.IsMarking
                if not is_marking:
                    self.marking_in_progress = False
                    break
                time.sleep(0.5)
        except Exception:
            self.marking_in_progress = False

    def is_marking(self):
        """
        Returns True if marking is in progress.
        """
        if self.use_socket:
            return self.marking_in_progress
        else:
            if self.laser_activex:
                try:
                    return self.laser_activex.Operation.IsMarking
                except:
                    return False
            return False 