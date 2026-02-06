import json
import pyodbc
import socket
import datetime

SETTINGS_FILE = 'settings.json'
JOB_SETTINGS_FILE = 'job_settings.json'

# Load settings
with open(SETTINGS_FILE, 'r') as f:
    settings = json.load(f)

LASER_IP = settings['laser']['ip']
LASER_PORT = int(settings['laser']['port'])
DB = settings['database']

# Load job settings
def load_job_settings():
    with open(JOB_SETTINGS_FILE, 'r') as f:
        return json.load(f)

# Fetch latest MES data from SQL Server
def fetch_latest_mes_data():
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={DB['server']};DATABASE={DB['name']};UID={DB['username']};PWD={DB['password']}"
    )
    conn = pyodbc.connect(conn_str, autocommit=True)
    cursor = conn.cursor()
    cursor.execute("SELECT TOP 1 data FROM mes_data ORDER BY id DESC")
    row = cursor.fetchone()
    conn.close()
    if row:
        return json.loads(row[0])
    return None

# Build laser command string
def build_laser_command(job, mes_data, mode='WX'):
    # mode: 'WX' for write, 'RX' for read
    job_number = str(job['job_number']).zfill(4)
    num_blocks = job['num_blocks']
    char_strings = job['char_strings_per_block']
    commands = []
    for blk in range(num_blocks):
        blk_str = str(blk).zfill(3)
        # Build character string from MES fields (concatenate all fields for now)
        char_str = ''
        if mes_data:
            char_str = ','.join(str(mes_data.get(f, '')) for f in mes_data.keys())
        cmd = f"{mode},JOB={job_number},BLK={blk_str},CharacterString={char_str}\r"
        commands.append(cmd)
    return commands

# Send command to laser and receive response
def send_command_to_laser(command):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.connect((LASER_IP, LASER_PORT))
        s.sendall(command.encode('utf-8'))
        response = s.recv(4096)
        return response.decode('utf-8')

# Main demonstration function
def main():
    job_settings = load_job_settings()
    if not job_settings:
        print('No job settings found.')
        return
    # For demo, use the first job
    job = job_settings[0]
    mes_data = fetch_latest_mes_data()
    if not mes_data:
        print('No MES data found.')
        return
    # Build and send WX command(s)
    wx_cmds = build_laser_command(job, mes_data, mode='WX')
    for cmd in wx_cmds:
        print('Sending to laser:', cmd.strip())
        resp = send_command_to_laser(cmd)
        print('Laser response:', resp.strip())
    # Build and send RX command(s) for verification
    rx_cmds = build_laser_command(job, mes_data, mode='RX')
    for cmd in rx_cmds:
        print('Sending to laser (read):', cmd.strip())
        resp = send_command_to_laser(cmd)
        print('Laser response (read):', resp.strip())

if __name__ == '__main__':
    main() 