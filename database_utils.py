import json
import pyodbc
import os

def get_sqlserver_conn_str():
    """
    Get SQL Server connection string from settings.json
    Always reads the latest settings from the file
    """
    try:
        with open('settings.json', 'r') as f:
            settings = json.load(f)
        db = settings['database']
        return (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={db['server']};DATABASE={db['name']};UID={db['username']};PWD={db['password']}"
        )
    except Exception as e:
        print(f"Error reading database settings: {e}")
        # Return a default connection string as fallback
        return (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER=localhost;DATABASE=MESDB3;UID=sa;PWD=sql_123"
        )

def test_database_connection():
    """
    Test if the current database connection works
    Returns (success, error_message)
    """
    try:
        conn_str = get_sqlserver_conn_str()
        conn = pyodbc.connect(conn_str, timeout=5)
        conn.close()
        return True, None
    except Exception as e:
        return False, str(e)

def ensure_database_exists():
    """
    Ensure the database exists, create it if it doesn't
    Returns (success, error_message)
    """
    try:
        conn_str = get_sqlserver_conn_str()
        
        # First try to connect to the target database
        try:
            conn = pyodbc.connect(conn_str, autocommit=True)
            conn.close()
            return True, None
        except pyodbc.Error as e:
            if 'Cannot open database' in str(e):
                # Database doesn't exist, try to create it
                try:
                    # Connect to master database to create the target database
                    with open('settings.json', 'r') as f:
                        settings = json.load(f)
                    db = settings['database']
                    
                    master_conn_str = (
                        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
                        f"SERVER={db['server']};DATABASE=master;UID={db['username']};PWD={db['password']}"
                    )
                    
                    conn = pyodbc.connect(master_conn_str, autocommit=True)
                    cursor = conn.cursor()
                    cursor.execute(f"CREATE DATABASE [{db['name']}]")
                    cursor.close()
                    conn.close()
                    return True, None
                except Exception as create_error:
                    return False, f"Could not create database: {create_error}"
            else:
                return False, f"Database connection error: {e}"
    except Exception as e:
        return False, f"General error: {e}"

def get_database_settings():
    """
    Get current database settings from settings.json
    """
    try:
        with open('settings.json', 'r') as f:
            settings = json.load(f)
        return settings.get('database', {})
    except Exception as e:
        print(f"Error reading database settings: {e}")
        return {}

def get_savior_database_settings():
    """
    Get SAVIOR database settings from settings.json
    """
    try:
        with open('settings.json', 'r') as f:
            settings = json.load(f)
        return settings.get('savior_database', {})
    except Exception as e:
        print(f"Error reading savior_database settings: {e}")
        return {}

def ensure_database(db_settings):
    """
    Ensure database and required tables exist
    """
    try:
        conn_str = f"DRIVER={{SQL Server}};SERVER={db_settings['server']};DATABASE={db_settings['name']};UID={db_settings['username']};PWD={db_settings['password']}"
        with pyodbc.connect(conn_str) as conn:
            cursor = conn.cursor()
            
            # Create users table if it doesn't exist
            cursor.execute("""
                IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='users' AND xtype='U')
                CREATE TABLE users (
                    id int IDENTITY(1,1) PRIMARY KEY,
                    username varchar(50) UNIQUE NOT NULL,
                    password varchar(255) NOT NULL,
                    role varchar(20) NOT NULL DEFAULT 'operator',
                    finger_id varchar(50) NULL,
                    last_login datetime NULL,
                    created_at datetime DEFAULT GETDATE()
                )
            """)
            
            # Add finger_id column if it doesn't exist (for existing tables)
            cursor.execute("""
                IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS 
                              WHERE TABLE_NAME = 'users' AND COLUMN_NAME = 'finger_id')
                ALTER TABLE users ADD finger_id varchar(50) NULL
            """)
            
            # Create default admin user if no users exist (bootstrap for new systems)
            cursor.execute("SELECT COUNT(*) FROM users")
            user_count = cursor.fetchone()[0]
            
            if user_count == 0:
                import hashlib
                default_admin_password = "admin123"
                hashed_password = hashlib.sha256(default_admin_password.encode()).hexdigest()
                cursor.execute("""
                    INSERT INTO users (username, password, role, finger_id) 
                    VALUES (?, ?, ?, ?)
                """, ("admin", hashed_password, "admin", "00"))
                print("[INFO] Created default admin user: username='admin', password='admin123'")
                print("[WARNING] Please change the default admin password after first login!")
            
            # Create event_log table if it doesn't exist
            cursor.execute("""
                IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='event_log' AND xtype='U')
                CREATE TABLE event_log (
                    id int IDENTITY(1,1) PRIMARY KEY,
                    timestamp datetime DEFAULT GETDATE(),
                    event_type varchar(50),
                    message text,
                    user_id varchar(50),
                    severity varchar(20) DEFAULT 'INFO'
                )
            """)
            
            conn.commit()
            print("[INFO] Database tables ensured")
            
    except Exception as e:
        print(f"[ERROR] Failed to ensure database: {e}")

def update_database_settings(new_settings):
    """
    Update database settings in settings.json
    """
    try:
        with open('settings.json', 'r') as f:
            settings = json.load(f)
        
        settings['database'] = new_settings
        
        with open('settings.json', 'w') as f:
            json.dump(settings, f, indent=2)
        
        return True
    except Exception as e:
        print(f"Error updating database settings: {e}")
        return False
