import json
import hashlib
import os
from datetime import datetime
import logging
from typing import Dict, Optional

class LoginSystem:
    def __init__(self, users_file: str = "users.json"):
        self.users_file = users_file
        self.current_user: Optional[Dict] = None
        self.setup_logging()
        self.load_users()

    def setup_logging(self):
        """Setup logging configuration"""
        log_dir = "logs"
        if not os.path.exists(log_dir):
            os.makedirs(log_dir)
        
        logging.basicConfig(
            filename=os.path.join(log_dir, f"login_{datetime.now().strftime('%Y%m%d')}.log"),
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s'
        )

    def load_users(self):
        """Load users from JSON file"""
        try:
            if os.path.exists(self.users_file):
                with open(self.users_file, 'r') as f:
                    self.users = json.load(f)
            else:
                # Create default admin user if no users file exists
                self.users = {
                    "admin": {
                        "password": self._hash_password("admin123"),
                        "role": "admin",
                        "last_login": None
                    }
                }
                self.save_users()
        except Exception as e:
            logging.error(f"Error loading users: {e}")
            self.users = {}

    def save_users(self):
        """Save users to JSON file"""
        try:
            with open(self.users_file, 'w') as f:
                json.dump(self.users, f, indent=4)
        except Exception as e:
            logging.error(f"Error saving users: {e}")

    def _hash_password(self, password: str) -> str:
        """Hash password using SHA-256"""
        return hashlib.sha256(password.encode()).hexdigest()

    def login(self, username: str, password: str) -> bool:
        """Authenticate user"""
        try:
            if username not in self.users:
                logging.warning(f"Login attempt failed: User {username} not found")
                return False

            if self.users[username]["password"] != self._hash_password(password):
                logging.warning(f"Login attempt failed: Invalid password for user {username}")
                return False

            # Update last login time
            self.users[username]["last_login"] = datetime.now().isoformat()
            self.save_users()

            # Set current user
            self.current_user = {
                "username": username,
                "role": self.users[username]["role"]
            }

            logging.info(f"User {username} logged in successfully")
            return True

        except Exception as e:
            logging.error(f"Error during login: {e}")
            return False

    def logout(self):
        """Logout current user"""
        if self.current_user:
            logging.info(f"User {self.current_user['username']} logged out")
            self.current_user = None

    def add_user(self, username: str, password: str, role: str = "user") -> bool:
        """Add new user (admin only)"""
        if not self.current_user or self.current_user["role"] != "admin":
            logging.warning("Unauthorized attempt to add user")
            return False

        try:
            if username in self.users:
                logging.warning(f"User {username} already exists")
                return False

            self.users[username] = {
                "password": self._hash_password(password),
                "role": role,
                "last_login": None
            }
            self.save_users()
            logging.info(f"User {username} added successfully")
            return True

        except Exception as e:
            logging.error(f"Error adding user: {e}")
            return False

    def change_password(self, username: str, new_password: str) -> bool:
        """Change user password"""
        if not self.current_user or (self.current_user["username"] != username and self.current_user["role"] != "admin"):
            logging.warning("Unauthorized password change attempt")
            return False

        try:
            if username not in self.users:
                logging.warning(f"User {username} not found")
                return False

            self.users[username]["password"] = self._hash_password(new_password)
            self.save_users()
            logging.info(f"Password changed for user {username}")
            return True

        except Exception as e:
            logging.error(f"Error changing password: {e}")
            return False

    def get_current_user(self) -> Optional[Dict]:
        """Get current user information"""
        return self.current_user

    def is_admin(self) -> bool:
        """Check if current user is admin"""
        return self.current_user and self.current_user["role"] == "admin" 