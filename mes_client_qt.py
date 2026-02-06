import socket
import threading
import pyodbc
import time
import json
from datetime import datetime

from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QTreeWidget, QTreeWidgetItem, 
                             QHeaderView, QPushButton, QHBoxLayout, QSplitter,
                             QFrame, QLabel, QDialog, QTableWidget, QTableWidgetItem, QMessageBox, QGroupBox,
                             QListWidget, QListWidgetItem)

MES_TABLE = 'mes_data'
SETTINGS_FILE = 'settings.json'

# Helper to load DB connection string from settings.json
def get_sqlserver_conn_str():
    with open(SETTINGS_FILE, 'r') as f:
        settings = json.load(f)
    db = settings['database']
    return (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={db['server']};DATABASE={db['name']};UID={db['username']};PWD={db['password']}"
    )

# Define columns as in MES_FIELDS
MES_COLUMNS = [
    'header', 'timestamp', 'device_id', 'data_length', 'blanks', 'new_data_flag', 'last_seq', 'status',
    'trim_seq', 'body_number', 'model_name', 'trim_level', 'id_approval_no', 'vin', 'domestic_code',
    'prod_year', 'const1', 'prod_mm', 'tm_remove_spec_req', 'space1', 'ext_color', 'int_color',
    'bdytype', 'engine_no', 'rsv2', 'total_weight', 'max_traction_weight', 'frt_axle_weight',
    'rr_axle_weight', 'space2', 'idtype_region', 'p_c', 'prod_mm_yy', 'space3', 'trim_line', 'prod_mm_yy2'
]

class MESClientQt:
    def __init__(self, ip, port, device_id = 'DOAP342'):
        self.ip = ip
        self.port = port
        self.device_id = device_id
        self._stop_event = threading.Event()
        self.thread = None
        self.latest_data = None
        self._ensure_db()

    def _ensure_db(self):
        conn_str = get_sqlserver_conn_str()
        conn = pyodbc.connect(conn_str, autocommit=True)
        c = conn.cursor()
        columns_sql = ',\n'.join([f'[{col}] NVARCHAR(MAX)' for col in MES_COLUMNS])
        c.execute(f'''
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='{MES_TABLE}' and xtype='U')
            CREATE TABLE {MES_TABLE} (
                id INT IDENTITY(1,1) PRIMARY KEY,\n{columns_sql},\nreceived_at DATETIME DEFAULT GETDATE()
            )''')
        conn.close()

    def start(self):
        self._stop_event.clear()
        if not self.thread or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._poll_loop, daemon=True)
            self.thread.start()

    def stop(self):
        self._stop_event.set()
        if self.thread:
            self.thread.join(timeout=2)

    def _poll_loop(self):
        while not self._stop_event.is_set():
            sock = None
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(10.0)
                sock.connect((self.ip, self.port))
                request = self._build_mes_request()
                sock.sendall(request)
                data = b''
                while len(data) < 204 and not self._stop_event.is_set():
                    try:
                        chunk = sock.recv(204 - len(data))
                        if not chunk:
                            break
                        data += chunk
                    except socket.timeout:
                        break
                print(f" Mes data response all : ====================================================Response ({data}  /{len(data)} bytes)")        
                if len(data) >= 200:  # Accept responses that are at least 200 bytes (MES data minimum)
                    parsed = self._parse_mes_response(data)
                    print(f" Mes data response ok: ====================================================Response ({len(data)} bytes)")
 
                    self._store_data_structured(parsed)
                    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    self.latest_data = (
                        data.decode('ascii', errors='ignore'),
                        parsed,
                        "OK",
                        timestamp
                    )
                    ack = self._build_mes_ack(data)
                    sock.sendall(ack)
                else:
                    self._log_error(f"Incomplete response ({len(data)}/204 bytes)")
                    print(f" Mes data response ng : ====================================================Incomplete response ({len(data)}/204 bytes)")
            except Exception as e:
                self._log_error(str(e))
                print(f" Mes client conenciton error : ====================================================conect esponse ({e}/222 bytes)")
            finally:
                if sock:
                    try:
                        sock.close()
                    except:
                        pass
                if not self._stop_event.is_set():
                    time.sleep(2)

    def _build_mes_request(self):
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        return ''.join([
            'S',
            timestamp,
            self.device_id.ljust(7)[:7],
            '00000',
            ' ' * 13
        ]).encode('ascii')

    def _parse_mes_response(self, data):
        decoded = data.decode('ascii', errors='ignore')
        parsed = {col: '' for col in MES_COLUMNS}
        
        def safe_get(start, end, default=''):
            if start < len(decoded):
                return decoded[start:min(end, len(decoded))]
            return default
        
        # Header section (positions 0-39)
        parsed['timestamp'] = safe_get(1, 15)
        parsed['device_id'] = safe_get(15, 22).strip()
        parsed['data_length'] = safe_get(22, 27)
        parsed['blanks'] = safe_get(27, 40)
        
        # Status and flags (positions 40-46)
        parsed['new_data_flag'] = safe_get(40, 42)  # SN/SR (2 chars)
        parsed['last_seq'] = ''  # Skip last_seq field
        parsed['status'] = safe_get(42, 43)  # Status (1 char)
        
        # Vehicle data section - based on actual response pattern
        parsed['trim_seq'] = safe_get(43, 47).strip()  # TRIM_SEQ (4 chars) - "SNY0"
        parsed['body_number'] = safe_get(47, 57).strip()  # CAR_TYPE (10 chars) - "621HQA 744"
        parsed['model_name'] = safe_get(57, 69).strip()  # MODEL_NM (12 chars) - "458GRAND i10"
        parsed['trim_level'] = safe_get(69, 79).strip()  # TRIM_LEVEL (10 chars) - "   GL"
        parsed['id_approval_no'] = safe_get(79, 96).strip()  # IDL_ANO (17 chars) - spaces
        parsed['vin'] = safe_get(96, 113).strip()  # VIN (17 chars) - "MALB341CLTM4525903"
        parsed['domestic_code'] = safe_get(113, 114).strip()  # Domestic Code (1 char) - space
        parsed['prod_year'] = safe_get(114, 118).strip()  # Production YYYY (4 chars) - "2026"
        parsed['const1'] = safe_get(118, 119).strip()  # Const / (1 char) - "/"
        parsed['prod_mm'] = safe_get(119, 121).strip()  # Production MM (2 chars) - "02"
        parsed['tm_remove_spec_req'] = safe_get(121, 122).strip()  # TM REMOVED SPEC REQ (1 char) - space
        parsed['space1'] = safe_get(122, 123).strip()  # IDL_AXLE (1 char) - space
        parsed['ext_color'] = safe_get(125, 128).strip()  # External Color (3 chars) - "SAW"
        parsed['int_color'] = safe_get(128, 131).strip()  # Internal Color (3 chars) - "NFB"
        parsed['bdytype'] = safe_get(131, 141).strip()  # BDYTYPE (10 chars) - spaces
        parsed['engine_no'] = safe_get(141, 153).strip()  # Engine No (12 chars) - "G4LASM577357"
        parsed['rsv2'] = safe_get(153, 156).strip()  # RSV2 (3 chars) - spaces
        parsed['total_weight'] = safe_get(156, 160).strip()  # Total Weight (4 chars) - spaces
        parsed['max_traction_weight'] = safe_get(160, 164).strip()  # Max Traction Weight (4 chars) - spaces
        parsed['frt_axle_weight'] = safe_get(164, 168).strip()  # Frt Axle Weight (4 chars) - spaces
        parsed['rr_axle_weight'] = safe_get(168, 172).strip()  # Rr Axle Weight (4 chars) - spaces
        parsed['space2'] = safe_get(172, 176).strip()  # MLW (4 chars) - spaces
        parsed['space3'] = safe_get(176, 180).strip()  # MTW (4 chars) - spaces
        parsed['trim_line'] = safe_get(180, 184).strip()  # MFYEAR (4 chars) - spaces
        parsed['prod_mm_yy2'] = safe_get(184, 188).strip()  # MDYEAR (4 chars) - spaces
        parsed['idtype_region'] = safe_get(188, 191).strip()  # IDTYPE(Region) (3 chars) - "161"
        parsed['p_c'] = safe_get(191, 194).strip()  # P/C (3 chars) - "P/C"
        parsed['prod_mm_yy'] = safe_get(194, 204).strip()  # RSV3 (9 chars) - spaces
        return parsed

    def _store_data_structured(self, parsed):
        try:
            conn_str = get_sqlserver_conn_str()
            with pyodbc.connect(conn_str, autocommit=True) as conn:
                cursor = conn.cursor()
                columns = ','.join(f'[{k}]' for k in parsed.keys())
                placeholders = ','.join(['?'] * len(parsed))
                values = [parsed[k] for k in parsed.keys()]
                # if not  values or  values == "null":
                #     pass
                # else:
                cursor.execute(f'INSERT INTO {MES_TABLE} ({columns}) VALUES ({placeholders})', values)
        except Exception as e:
            self._log_error(f"Database error: {str(e)}")

    def _log_error(self, message):
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        self.latest_data = (message, '', 'ERR reveiving', timestamp)
        print(f"MESClient Error [{timestamp}]: {message}")
        # QMessageBox.warning(self, "No Selection", "Select an alarm to reset.")


    def _build_mes_ack(self, response_data):
        decoded = response_data.decode('ascii', errors='ignore')
        return ''.join([
            'A',
            decoded[1:15],
            decoded[15:22],
            decoded[22:27],
            'OK',
            ' ' * 11,
            decoded[40:]
        ]).encode('ascii')

    def get_latest_data(self):
        conn_str = get_sqlserver_conn_str()
        conn = pyodbc.connect(conn_str, autocommit=True)
        c = conn.cursor()
        c.execute(f'SELECT TOP 1 header, model_name, status, received_at FROM {MES_TABLE} ORDER BY id DESC')
        row = c.fetchone()
        conn.close()
        return row if row else None 