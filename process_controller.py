from devices import LaserMarker, KeyenceCamera, AdvantechIOModule, MitsubishiServo, FingerSensor
from user_db import get_user_by_finger_id, check_supervisor_password

class ProcessController:
    def __init__(self, config):
        self.laser = LaserMarker(config['laser_ip'], config['laser_port'])
        self.camera = KeyenceCamera(config['camera_ip'], config['camera_port'])
        self.io = AdvantechIOModule(config['io_ip'], config['io_port'])
        self.servo = MitsubishiServo(config['ethercat_interface'])
        self.finger = FingerSensor(ip=config.get('finger_ip'), port=config.get('finger_port'), usb_port=config.get('finger_usb'))
        self.state = 'IDLE'
        self.current_user = None

    def login(self, finger_id):
        user = get_user_by_finger_id(finger_id)
        if user:
            self.current_user = user
            return True, user
        return False, None

    def alarm_reset(self, finger_id=None, bypass_password=None):
        if finger_id:
            user = get_user_by_finger_id(finger_id)
            if user and user[2] in ['admin', 'maintenance']:
                # user[2] is role
                # Reset alarm logic here
                return True
        if bypass_password:
            if check_supervisor_password(bypass_password):
                # Supervisor bypass
                return True
        return False

    def start_marking(self, data):
        # Send data to laser, start marking
        pass

    def inspect_label(self):
        # Trigger camera, get result
        pass

    def move_servo_to_cut(self):
        # Move servo to cutting position
        pass

    def run_state_machine(self):
        # Main process loop/state machine
        pass 