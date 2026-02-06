import sys
import ctypes
from ctypes import c_uint32, c_int, c_double, c_uint16, c_ubyte, c_char, c_void_p, byref, create_string_buffer
from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QComboBox, QMessageBox, QTabWidget, QLineEdit,QSpinBox)
from PyQt5.QtCore import QTimer

#  absolute/Relative position mode
PAR_AxVelLow = 400
PAR_AxVelHigh = 401
PAR_AxAcc = 403
PAR_AxDec = 404
PAR_AxJerk = 0

 #  Homing mode
PAR_AxHomeVelLow = 415
PAR_AxHomeVelHigh = 416
PAR_AxHomeAcc = 417
PAR_AxHomeDec = 418
PAR_AxHomeJerk = 419
PAR_AxHomeCrossDistance = 408
PAR_AxHomeMode = 332

 #  jog mode
PAR_AxJogVelLow = 695
PAR_AxJogVelHigh = 696
PAR_AxJogAcc = 697
PAR_AxJogDec = 698
PAR_AxJogJerk = 699



STATE_NAMES = {
    0: "Disabled", 1: "Ready", 2: "Stopping", 3: "Error Stop",
    4: "Homing", 5: "PTP Motion", 6: "Continuous", 7: "Group",
    8: "Jog", 9: "MPG"
}

DLL_PATH = r"C:\Program Files (x86)\Advantech\Common Motion\Public\ADVMOT.dll"

try:
    advmot = ctypes.cdll.LoadLibrary(DLL_PATH)
except Exception as e:
    print("Cannot load ADVMOTapi.dll:", e)
    sys.exit(1)
advmot.Acm_SetF64Property.argtypes = [c_void_p, c_uint32, c_double]
advmot.Acm_SetF64Property.restype = c_uint32
def err_msg(code):
    buf = create_string_buffer(256)
    advmot.Acm_GetErrorMessage(c_uint32(code), buf, 256)
    return buf.value.decode()

def safe_call(fn, *args):
    ret = fn(*args)
    if ret != 0:
        raise RuntimeError(f"{fn.__name__} failed: {err_msg(ret)} (0x{ret:X})")
    return ret

class AdvantechController:
    def __init__(self):
        self.dev_handle = c_void_p()
        self.axis_handle = c_void_p()
        self.device_num = None
        self.axis_count = 0

    def discover_devices(self):
        class DeviceInfo(ctypes.Structure):
            _fields_ = [("DeviceNum", c_uint32), ("DeviceName", c_char * 50), ("NumSubDevices", ctypes.c_short)]

        dev_list = (DeviceInfo * 16)()
        count = c_uint32()
        safe_call(advmot.Acm_GetAvailableDevs, byref(dev_list), c_uint32(16), byref(count))

        if count.value == 0:
            raise RuntimeError("No Advantech device found.")

        devices = []
        for i in range(count.value):
            dev_name = dev_list[i].DeviceName.decode('utf-8').strip('\x00')
            if "PCIE-1203-10AE" in dev_name and "M0" in dev_name:
                devices.append({
                    'DeviceNum': dev_list[i].DeviceNum,
                    'DeviceName': dev_name,
                    'NumSubDevices': dev_list[i].NumSubDevices
                })

        if not devices:
            raise RuntimeError("No PCIE-1203-10AE (M0) device found.")

        return devices
    
        
    def set_ext_drive(self, enable):
        safe_call(advmot.Acm_AxSetExtDrive, self.axis_handle, c_int(enable))    
        
    def open_device(self, device_num):
        self.device_num = device_num
        self.dev_handle = c_void_p()
        error_code = advmot.Acm_DevOpen(c_uint32(self.device_num), byref(self.dev_handle))
        if error_code != 0:
            error_msg = err_msg(error_code)
            print(f"Failed to open device: {error_msg}")
            return None
        return self.dev_handle

    def close_device(self):
        if self.axis_handle:
            try:
                advmot.Acm_AxClose(byref(self.axis_handle))
            except:
                pass
            self.axis_handle = None
        if self.dev_handle:
            try:
                advmot.Acm_DevClose(byref(self.dev_handle))
            except:
                pass
            self.dev_handle = None

    def open_axis(self, axis_index):
        self.axis_handle = c_void_p()
        ret = advmot.Acm_AxOpen(self.dev_handle, c_uint16(axis_index), byref(self.axis_handle))
        if ret != 0:
            raise RuntimeError(f"Failed to open axis {axis_index}: {err_msg(ret)}")
        return self.axis_handle


    def servo_on(self, enable):
        safe_call(advmot.Acm_AxSetSvOn, self.axis_handle, c_int(enable))
        
    def Error_Reset(self):
        safe_call(advmot.Acm_AxResetError, self.axis_handle, c_int())
        
    def Error_Clear(self):
        safe_call(advmot.Acm_AxResetError, self.axis_handle, c_int())

    def move_rel(self, dist):
        safe_call(advmot.Acm_AxMoveRel, self.axis_handle, c_double(dist))

    def move_abs(self, pos):
        safe_call(advmot.Acm_AxMoveAbs, self.axis_handle, c_double(pos))

    def stop(self):
        safe_call(advmot.Acm_AxStop, self.axis_handle)

    def get_state(self):
        state = c_uint16()
        safe_call(advmot.Acm_AxGetState, self.axis_handle, byref(state))
        return state.value

    def get_cmd_pos(self):
        pos = c_double()
        safe_call(advmot.Acm_AxGetCmdPosition, self.axis_handle, byref(pos))
        return pos.value

    def get_actual_pos(self):
        pos = c_double()
        safe_call(advmot.Acm_AxGetActualPosition, self.axis_handle, byref(pos))
        return pos.value

    def get_velocity(self):
        vel = c_double()
        safe_call(advmot.Acm_AxGetCmdVelocity, self.axis_handle, byref(vel))
        return vel.value

    def home(self, mode=137, direction=0):
        safe_call(advmot.Acm_AxHome, self.axis_handle, c_int(mode), c_int(direction))
        
    def jog(self,p_n):
        safe_call(advmot.Acm_AxJog, self.axis_handle,p_n)
        
    #  absolute/Relative position mode
    def set_params(self, v_low, v_high, acc, dec, jerk=0):
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxVelLow), c_double(v_low))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxVelHigh), c_double(v_high))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxAcc), c_double(acc))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxDec), c_double(dec))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJerk), c_double(jerk))   
    #  Home mode   
    def set_home_params(self, cross_dist, v_low, v_high, acc, dec, jer):
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeCrossDistance), c_double(cross_dist))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeVelLow), c_double(v_low))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeVelHigh), c_double(v_high))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeAcc), c_double(acc))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeDec), c_double(dec))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxHomeJerk), c_double(jer))
     #  Jog mode            
    def set_Jog_params(self, j_time , v_low, v_high, acc, dec):
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJogVLTime), c_double(j_time))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJogVelLow), c_double(v_low))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJogVelHigh), c_double(v_high))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJogAcc), c_double(acc))
        safe_call(advmot.Acm_SetF64Property, self.axis_handle, c_uint32(PAR_AxJogDec), c_double(dec))
        

class MainUI(QWidget):
    def __init__(self):
        super().__init__()
        self.controller = AdvantechController()
        self.init_ui()
        try:
            devices = self.controller.discover_devices()
            if devices:
                dev_handle = self.controller.open_device(devices[0]['DeviceNum'])
                if dev_handle:
                    self.populate_axes(len(devices))
                    for axis_num in range(len(devices)):
                        self.controller.open_axis(axis_num)
        except Exception as ex:
            QMessageBox.warning(self, "Device Error", str(ex))

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_status)
        self.timer.start(500)
        
        self.p_n = None

    def init_ui(self):
        self.setWindowTitle("Advantech Servo Axis Control")
        self.resize(1000, 600)
        main_layout = QVBoxLayout(self)

        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)

        tab_motion = QWidget()
        layout_motion = QVBoxLayout(tab_motion)

        axis_sel_layout = QHBoxLayout()
        axis_sel_layout.addWidget(QLabel("Select Axis:"))
        self.combo_axis = QComboBox()
        axis_sel_layout.addWidget(self.combo_axis)
        layout_motion.addLayout(axis_sel_layout)
        top_layout  = QHBoxLayout()
        self.lbl_state = QLabel("State: Unknown")
        top_layout.addWidget(self.lbl_state)
        self.lbl_position = QLabel("Position: Unknown")
        top_layout.addWidget(self.lbl_position)
        self.lbl_velocity = QLabel("Velocity: Unknown")
        top_layout.addWidget(self.lbl_velocity)

        self.lbl_target_position = QLabel("Target Position:")
        top_layout.addWidget(self.lbl_target_position)
        self.target_position_input = QLineEdit()
        top_layout.addWidget(self.target_position_input)
        top_layout2 = QHBoxLayout()
        
        self.btn_jog_p = QPushButton("Jog +")
        self.btn_jog_p.pressed.connect(lambda: self.jog_Start(1))
        self.btn_jog_p.released.connect(lambda: self.jog_Stop(0))
        top_layout2.addWidget(self.btn_jog_p)
        
        self.btn_jog_n = QPushButton("Jog -")
        self.btn_jog_n.pressed.connect(lambda: self.jog_Start(0))
        self.btn_jog_n.released.connect(lambda: self.jog_Stop(0))
        top_layout2.addWidget(self.btn_jog_n)
        
        
        top_layout.addWidget(self.target_position_input)
         
        

        
        top_layout3 = QHBoxLayout()
        self.btn_servo = QPushButton("Servo ON")
        self.btn_servo.setCheckable(True)
        self.btn_servo.toggled.connect(self.servo_toggle)
        top_layout3.addWidget(self.btn_servo)
        
                
        self.btn_AlmReset = QPushButton("Reset")
        self.btn_AlmReset.pressed.connect(lambda: self.servo_AlmReset(1))  # Send 1 on press
        self.btn_AlmReset.released.connect(lambda: self.servo_AlmReset(0))  # Send 0 on release
        top_layout3.addWidget(self.btn_AlmReset)
        
        self.btn_ErrClear = QPushButton("Error Clear")
        self.btn_ErrClear.pressed.connect(lambda: self.servo_ErrClr(1))  # Send 1 on press
        self.btn_ErrClear.released.connect(lambda: self.servo_ErrClr(0))  # Send 0 on release
        top_layout3.addWidget(self.btn_ErrClear)
        
        layout_motion.addLayout(top_layout)
        layout_motion.addLayout(top_layout2)
        layout_motion.addLayout(top_layout3)        

        self.btn_move_abs = QPushButton("Move Absolute")
        self.btn_move_abs.clicked.connect(self.move_absolute)
        layout_motion.addWidget(self.btn_move_abs)

        self.btn_move_rel = QPushButton("Move Relative")
        self.btn_move_rel.clicked.connect(self.move_relative)
        layout_motion.addWidget(self.btn_move_rel)

        self.btn_stop = QPushButton("Stop")
        self.btn_stop.clicked.connect(self.stop_motion)
        layout_motion.addWidget(self.btn_stop)
        
        self.btn_home = QPushButton("Home")
        self.btn_home.clicked.connect(self.home_motion)
        layout_motion.addWidget(self.btn_home)
        
        self.tabs.addTab(tab_motion, "Motion Control")
        param_layout = QHBoxLayout()
        
        self.spin_distance = QSpinBox()
        self.spin_distance.setRange(0, 10_000_000)
        self.spin_distance.setValue(1000)
        param_layout.addWidget(QLabel("Distance (pulse):"))
        param_layout.addWidget(self.spin_distance)

        self.spin_vel_low = QSpinBox()
        self.spin_vel_low.setRange(0, 1_000_000)
        self.spin_vel_low.setValue(200)
        param_layout.addWidget(QLabel("Vel Low:"))
        param_layout.addWidget(self.spin_vel_low)

        self.spin_vel_high = QSpinBox()
        self.spin_vel_high.setRange(0, 1_000_000)
        self.spin_vel_high.setValue(800)
        param_layout.addWidget(QLabel("Vel High:"))
        param_layout.addWidget(self.spin_vel_high)

        self.spin_acc = QSpinBox()
        self.spin_acc.setRange(0, 1_000_000)
        self.spin_acc.setValue(1000)
        param_layout.addWidget(QLabel("Acceleration:"))
        param_layout.addWidget(self.spin_acc)

        self.spin_dec = QSpinBox()
        self.spin_dec.setRange(0, 1_000_000)
        self.spin_dec.setValue(10000)
        param_layout.addWidget(QLabel("Deceleration:"))
        param_layout.addWidget(self.spin_dec)

        layout_motion.addLayout(param_layout)
        
    def jog_motion(self,p_n):
        try:
            self.controller.set_ext_drive(1)
            self.controller.jog(p_n)
        except Exception as ex:
            QMessageBox.warning(self, "Jog Failed", str(ex))  
            
    def move_relative(self):
        try:
            self.controller.set_params(
                self.spin_vel_low.value(),
                self.spin_vel_high.value(),
                self.spin_acc.value(),
                self.spin_dec.value(),
                0)
            self.controller.move_rel(self.target_position_input.value())
        except Exception as ex:
            QMessageBox.warning(self, "Move Relative Failed", str(ex))

    def move_absolute(self):
        try:
            self.controller.set_params(
                self.spin_vel_low.value(),
                self.spin_vel_high.value(),
                self.spin_acc.value(),
                self.spin_dec.value(),
                0)
            self.controller.move_abs(self.target_position_input.value())
        except Exception as ex:
            QMessageBox.warning(self, "Move Absolute Failed", str(ex))
            
    def home_motion(self):
        try:
            self.controller.set_home_params(100,  # Example cross distance
                                            self.spin_vel_low.value(),
                                            self.spin_vel_high.value(),
                                            self.spin_acc.value(),
                                            self.spin_dec.value(),0)
            self.controller.home(mode=137, direction=0) 
        except Exception as ex:
            QMessageBox.warning(self, "Home Failed", str(ex))
            
    def Jog_Start(self):
        try:
            self.controller.set_jog_params(200,self.spin_vel_low.value(),
                                            self.spin_vel_high.value(),
                                            self.spin_acc.value(),
                                            self.spin_dec.value(),0)
            self.controller.set_ext_drive(1)
            self.controller.jog()
            
        except Exception as ex:
            QMessageBox.warning(self, "Jog Failed", str(ex))
            
    def Jog_Stop(self):
        try:
            self.controller.set_jog_params(200,self.spin_vel_low.value(),
                                            self.spin_vel_high.value(),
                                            self.spin_acc.value(),
                                            self.spin_dec.value(),0)
            self.controller.set_ext_drive(0)
            self.controller.jog()
            
        except Exception as ex:
            QMessageBox.warning(self, "Jog Failed", str(ex))
          
            

    def populate_axes(self, axis_count):
        for i in range(axis_count):
            self.combo_axis.addItem(f"Axis {i}")

    def update_status(self):
        if self.controller.axis_handle:
            state = self.controller.get_state()
            self.lbl_state.setText(f"State: {STATE_NAMES.get(state, 'Unknown')} ({state})")
            pos = self.controller.get_actual_pos()
            vel = self.controller.get_velocity()
            self.lbl_position.setText(f"Position: {pos}")
            self.lbl_velocity.setText(f"Velocity: {vel}")

    def servo_toggle(self, checked):
        try:
            self.controller.servo_on(int(checked))
            self.btn_servo.setText("Servo OFF" if checked else "Servo ON")
        except Exception as ex:
            QMessageBox.warning(self, "Servo Error", str(ex))
            self.btn_servo.setChecked(not checked)
            
    def servo_AlmReset(self,state):
        try:
            state_int = int(state)
            if state_int == 1:
               self.controller.Error_Reset()
               QMessageBox.warning(self, "Message", f"ResetDone:")
        except Exception as ex:
            QMessageBox.warning(self, "Error", f"Reset Not Done: {str(ex)}")

    def servo_ErrClr(self,state):
        try:
            state_int = int(state)
            if state_int == 1:
               self.controller.Error_Clear()
               QMessageBox.warning(self, "Message", f"Clear Done:")
        except Exception as ex:
            QMessageBox.warning(self, "Error", f"Clear Not Done: {str(ex)}")            

    def stop_motion(self):
        if not self.controller.axis_handle:
            QMessageBox.warning(self, "Error", "Axis not initialized!")
            return
        try:
            self.controller.stop()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Error stopping axis: {str(e)}")

    def closeEvent(self, event):
        self.controller.close_device()
        event.accept()

if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = MainUI()
    window.show()
    sys.exit(app.exec_())
