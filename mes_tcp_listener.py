import socket
import threading
import json
import datetime
import pyodbc
import os

MES_TCP_IP = '127.0.0.1'  # Listen on all interfaces
MES_TCP_PORT = 5000   # Change as needed
SETTINGS_FILE = 'settings.json'
FIELD_CONFIG_FILE = 'mes_field_config.json'

def load_settings():
    with open(SETTINGS_FILE, 'r') as f:
        return json.load(f)

def load_field_config():
    with open(FIELD_CONFIG_FILE, 'r') as f:
        return json.load(f)

def process_mes_data(data):
    # Load field config
    field_config = load_field_config()
    fields_to_keep = field_config.get('fields_to_keep', [])
    trimming_rules = field_config.get('trimming_rules', {})
    processed = {}
    for field in fields_to_keep:
        value = data.get(field, '')
        rules = trimming_rules.get(field, {})
        if isinstance(value, str):
            if rules.get('strip'):
                value = value.strip()
            if 'substr' in rules and isinstance(rules['substr'], list) and len(rules['substr']) == 2:
                start, end = rules['substr']
                value = value[start:end]
        processed[field] = value
    # Store in SQL Server
    store_mes_data(processed)

def store_mes_data(processed_data):
    # Load DB settings
    with open(SETTINGS_FILE, 'r') as f:
        settings = json.load(f)
    db = settings['database']
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={db['server']};DATABASE={db['name']};UID={db['username']};PWD={db['password']}"
    )
    try:
        conn = pyodbc.connect(conn_str, autocommit=True)
        cursor = conn.cursor()
        # Ensure table exists
        cursor.execute('''IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='mes_data' and xtype='U')
        CREATE TABLE mes_data (
            id INT IDENTITY(1,1) PRIMARY KEY,
            timestamp NVARCHAR(50),
            data NVARCHAR(MAX)
        )''')
        # Insert data
        timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        cursor.execute("INSERT INTO mes_data (timestamp, data) VALUES (?, ?)", timestamp, json.dumps(processed_data))
        conn.close()
        print('MES data stored in SQL Server:', processed_data)
    except Exception as e:
        print('Error storing MES data:', e)

def handle_client(conn, addr):
    with conn:
        print(f'Connected by {addr}')
        buffer = ''
        while True:
            data = conn.recv(4096)
            if not data:
                break
            buffer += data.decode('utf-8')
            while '\n' in buffer:
                line, buffer = buffer.split('\n', 1)
                try:
                    mes_data = json.loads(line)
                    process_mes_data(mes_data)
                except Exception as e:
                    print('Error parsing MES data:', e)

def start_mes_tcp_server():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((MES_TCP_IP, MES_TCP_PORT))
        s.listen()
        print(f'MES TCP server listening on {MES_TCP_IP}:{MES_TCP_PORT}')
        while True:
            conn, addr = s.accept()
            threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()

if __name__ == '__main__':
    start_mes_tcp_server() 