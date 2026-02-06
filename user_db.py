import sqlite3

DB_PATH = 'users.db'

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL,
        role TEXT NOT NULL,
        finger_id TEXT UNIQUE,
        password TEXT
    )''')
    conn.commit()
    conn.close()

def add_user(username, role, finger_id, password=None):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('INSERT INTO users (username, role, finger_id, password) VALUES (?, ?, ?, ?)',
              (username, role, finger_id, password))
    conn.commit()
    conn.close()

def get_user_by_finger_id(finger_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('SELECT * FROM users WHERE finger_id=?', (finger_id,))
    user = c.fetchone()
    conn.close()
    return user

def check_supervisor_password(password):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('SELECT * FROM users WHERE role="admin" AND password=?', (password,))
    user = c.fetchone()
    conn.close()
    return user is not None

def get_user_role(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('SELECT role FROM users WHERE user_id=?', (user_id,))
    result = c.fetchone()
    conn.close()
    return result[0] if result else None 