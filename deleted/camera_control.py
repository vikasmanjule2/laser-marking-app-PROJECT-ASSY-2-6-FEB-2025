import cv2
import numpy as np
import os
import json
from datetime import datetime
import win32com.client
import pythoncom

class CameraControl:
    def __init__(self, camera_type="face", ip="192.168.0.10", port=8502):
        """Initialize camera control with specified type (face or keyence)"""
        self.camera_type = camera_type
        self.camera = None
        self.is_connected = False
        self.is_running = False
        self.face_cascade = None
        self.known_faces = []
        self.known_names = []
        self.ip = ip
        self.port = port
        self.cvx = None
        self.remote_desktop_started = False
        self.update_mode = 0  # 0: Auto, 1: Manual
        
        if camera_type == "face":
            self.load_known_faces()

    def load_known_faces(self):
        """Load known faces from the faces directory"""
        faces_dir = "faces"
        if not os.path.exists(faces_dir):
            os.makedirs(faces_dir)
            return

        for filename in os.listdir(faces_dir):
            if filename.endswith(".jpg") or filename.endswith(".png"):
                name = os.path.splitext(filename)[0]
                image_path = os.path.join(faces_dir, filename)
                face_image = cv2.imread(image_path)
                if face_image is not None:
                    gray = cv2.cvtColor(face_image, cv2.COLOR_BGR2GRAY)
                    self.known_faces.append(gray)
                    self.known_names.append(name)

    def connect(self):
        """Connect to the camera based on type"""
        if self.camera_type == "face":
            return self._connect_face_camera()
        else:
            return self._connect_keyence_camera()

    def _connect_face_camera(self):
        """Connect to face recognition camera"""
        try:
            self.camera = cv2.VideoCapture(0)
            if self.camera.isOpened():
                self.is_connected = True
                self.face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
                return True
            return False
        except Exception as e:
            print(f"Face camera connection error: {str(e)}")
            return False

    def _connect_keyence_camera(self):
        """Connect to Keyence camera"""
        try:
            pythoncom.CoInitialize()
            self.cvx = win32com.client.Dispatch("CVH1X.CVH1XCtrl.1")
            self.cvx.Initialize()
            self.cvx.Address = self.ip
            self.cvx.Port = self.port
            ret = self.cvx.Connect()
            if ret == 0:
                self.is_connected = True
                return True
            return False
        except Exception as e:
            print(f"Keyence camera connection error: {str(e)}")
            return False

    def disconnect(self):
        """Disconnect from the camera"""
        if self.camera_type == "face":
            if self.camera:
                self.camera.release()
                self.is_connected = False
                self.is_running = False
        else:
            if self.cvx and self.cvx.Connected:
                if self.remote_desktop_started:
                    self.stop_remote_desktop()
                self.cvx.Disconnect()
                self.remote_desktop_started = False
                self.is_connected = False

    def start_preview(self, mode=0):
        """Start camera preview"""
        if not self.is_connected:
            return False

        if self.camera_type == "face":
            self.is_running = True
            return True
        else:
            return self.start_remote_desktop(mode)

    def stop_preview(self):
        """Stop camera preview"""
        if self.camera_type == "face":
            self.is_running = False
        else:
            self.stop_remote_desktop()

    def get_frame(self):
        """Get a frame from the camera"""
        if not self.is_connected:
            return None

        if self.camera_type == "face":
            return self._get_face_frame()
        else:
            return self._get_keyence_frame()

    def _get_face_frame(self):
        """Get frame from face recognition camera with face detection"""
        if not self.is_running:
            return None

        ret, frame = self.camera.read()
        if not ret:
            return None

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = self.face_cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(30, 30)
        )

        for (x, y, w, h) in faces:
            face_roi = gray[y:y+h, x:x+w]
            recognized = False
            
            for i, known_face in enumerate(self.known_faces):
                known_face_resized = cv2.resize(known_face, (w, h))
                result = cv2.matchTemplate(face_roi, known_face_resized, cv2.TM_CCOEFF_NORMED)
                min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)
                
                if max_val > 0.8:
                    cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 255, 0), 2)
                    cv2.putText(frame, self.known_names[i], (x, y-10),
                              cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2)
                    recognized = True
                    break
            
            if not recognized:
                cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 0, 255), 2)
                cv2.putText(frame, "Unknown", (x, y-10),
                          cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)

        return frame

    def _get_keyence_frame(self):
        """Get frame from Keyence camera"""
        if not self.remote_desktop_started:
            return None

        try:
            # Capture the remote desktop to a temporary file
            temp_file = "temp_capture.bmp"
            self.cvx.CaptureRemoteDesktop(temp_file)
            frame = cv2.imread(temp_file)
            os.remove(temp_file)
            return frame
        except Exception as e:
            print(f"Error getting Keyence frame: {str(e)}")
            return None

    def capture_face(self, name):
        """Capture a face and save it to the faces directory"""
        if not self.is_connected or self.camera_type != "face":
            return False

        ret, frame = self.camera.read()
        if not ret:
            return False

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = self.face_cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(30, 30)
        )

        if len(faces) == 1:
            x, y, w, h = faces[0]
            face_roi = gray[y:y+h, x:x+w]
            
            faces_dir = "faces"
            if not os.path.exists(faces_dir):
                os.makedirs(faces_dir)
            
            filename = f"{name}.jpg"
            filepath = os.path.join(faces_dir, filename)
            cv2.imwrite(filepath, face_roi)
            
            self.known_faces.append(face_roi)
            self.known_names.append(name)
            
            return True
        return False

    def start_remote_desktop(self, mode=0):
        """Start Keyence remote desktop"""
        if not self.cvx:
            return False
        
        if self.remote_desktop_started:
            return True
        
        self.update_mode = mode
        ret = self.cvx.StartRemoteDesktop(mode)
        if ret == 0:
            self.remote_desktop_started = True
            return True
        return False

    def update_remote_desktop(self):
        """Update Keyence remote desktop screen"""
        if not self.cvx or not self.remote_desktop_started:
            return False
        
        if self.update_mode != 1:
            return False
        
        ret = self.cvx.UpdateRemoteDesktop()
        return ret == 0

    def stop_remote_desktop(self):
        """Stop Keyence remote desktop"""
        if not self.cvx:
            return True
        
        if not self.remote_desktop_started:
            return True
        
        ret = self.cvx.StopRemoteDesktop()
        if ret == 0:
            self.remote_desktop_started = False
            return True
        return False

    def capture_image(self, filename):
        """Capture image from camera"""
        if not self.is_connected:
            return False

        if self.camera_type == "face":
            ret, frame = self.camera.read()
            if ret:
                cv2.imwrite(filename, frame)
                return True
        else:
            try:
                self.cvx.CaptureRemoteDesktop(filename)
                return True
            except:
                return False
        return False

    def enable_mouse_control(self, enable=True):
        """Enable/disable mouse control for Keyence camera"""
        if self.camera_type == "keyence" and self.cvx:
            self.cvx.EnableRemoteMouseOperation = enable
            return True
        return False

    def is_face_recognized(self):
        """Check if a known face is recognized in the current frame"""
        if not self.is_connected or self.camera_type != "face":
            return False

        frame = self.get_frame()
        if frame is None:
            return False

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = self.face_cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(30, 30)
        )

        for (x, y, w, h) in faces:
            face_roi = gray[y:y+h, x:x+w]
            
            for known_face in self.known_faces:
                known_face_resized = cv2.resize(known_face, (w, h))
                result = cv2.matchTemplate(face_roi, known_face_resized, cv2.TM_CCOEFF_NORMED)
                min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)
                
                if max_val > 0.8:
                    return True
        
        return False 