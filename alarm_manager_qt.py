import json
import datetime
import os
import operator
from PyQt5.QtCore import QObject, QTimer, pyqtSignal
import pyodbc
from mes_data_viewer_tab_qt import get_sqlserver_conn_str

ALARM_CONFIG_FILE = 'alarms_config.json'
ALARM_HISTORY_FILE = 'alarm_history.json'  # legacy fallback
ALARM_HISTORY_TABLE = 'alarms_history'

ALARM_OPERATORS = {
    '==': operator.eq,
    '!=': operator.ne,
    '>': operator.gt,
    '<': operator.lt,
    '>=': operator.ge,
    '<=': operator.le
}

class AlarmManager(QObject):
    alarm_triggered = pyqtSignal(dict)  # Emitted when a new alarm is triggered
    alarm_cleared = pyqtSignal(dict)    # Emitted when an alarm is cleared
    def __init__(self, tag_manager, parent=None):
        super().__init__(parent)
        self.tag_manager = tag_manager
        self.alarm_configs = []
        self.active_alarms = []
        self.alarm_history = []
        
        self.load_alarm_configs()
        # Ensure SQL tables exist and load alarm history from SQL (fallback to JSON if needed)
        self._ensure_alarm_tables()
        self.load_alarm_history()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_alarms)
        self.timer.start(1000)  # Check for alarms every second

    def load_alarm_configs(self):
        if os.path.exists(ALARM_CONFIG_FILE):
            with open(ALARM_CONFIG_FILE, 'r') as f:
                self.alarm_configs = json.load(f)
        else:
            # Create a default config if none exists
            self.alarm_configs = [
                {
                    "name": "High Temperature",
                    "tag": "Temperature",
                    "condition": ">",
                    "value": 100,
                    "message": "Machine temperature is critically high!",
                    "severity": "Critical"
                }
            ]
            with open(ALARM_CONFIG_FILE, 'w') as f:
                json.dump(self.alarm_configs, f, indent=4)

    def load_alarm_history(self):
        # Prefer SQL-backed history; fallback to legacy JSON file if DB not reachable
        try:
            conn_str = get_sqlserver_conn_str()
            with pyodbc.connect(conn_str, autocommit=True) as conn:
                cursor = conn.cursor()
                # Pull latest 200 records for UI
                cursor.execute(
                    f"""
                    IF OBJECT_ID('{ALARM_HISTORY_TABLE}', 'U') IS NOT NULL
                        SELECT TOP 200 name, 
                               CONVERT(varchar(19), [time], 120) as time,
                               message, status, severity,
                               CONVERT(varchar(19), cleared_time, 120) as cleared_time
                        FROM {ALARM_HISTORY_TABLE}
                        ORDER BY id DESC
                    ELSE
                        SELECT TOP 0 1,2,3,4,5,6
                    """
                )
                rows = cursor.fetchall()
                self.alarm_history = [
                    {
                        'name': r[0],
                        'time': r[1] or '',
                        'message': r[2] or '',
                        'status': r[3] or '',
                        'severity': r[4] or '',
                        'cleared_time': r[5] or ''
                    }
                    for r in rows
                ]
                return
        except Exception:
            # Fallback to legacy JSON history if available
            pass
        if os.path.exists(ALARM_HISTORY_FILE):
            try:
                with open(ALARM_HISTORY_FILE, 'r') as f:
                    self.alarm_history = json.load(f)
            except Exception:
                self.alarm_history = []

    def save_alarm_history(self):
        # Maintain legacy JSON file as a lightweight cache/fallback
        try:
            with open(ALARM_HISTORY_FILE, 'w') as f:
                json.dump(self.alarm_history, f, indent=4)
        except Exception:
            pass

    def _ensure_alarm_tables(self):
        # Ensure the SQL Server table for alarm history exists
        try:
            conn_str = get_sqlserver_conn_str()
            with pyodbc.connect(conn_str, autocommit=True) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    f"""
                    IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='{ALARM_HISTORY_TABLE}' and xtype='U')
                    CREATE TABLE {ALARM_HISTORY_TABLE} (
                        id INT IDENTITY(1,1) PRIMARY KEY,
                        name NVARCHAR(200) NOT NULL,
                        [time] DATETIME NOT NULL,
                        message NVARCHAR(MAX) NULL,
                        status NVARCHAR(50) NOT NULL,
                        severity NVARCHAR(50) NULL,
                        cleared_time DATETIME NULL
                    )
                    """
                )
        except Exception:
            # Do not crash the app if DB is not available at startup
            pass

    def check_alarms(self):
        # Check all alarm configs for triggering conditions
        for config in self.alarm_configs:
            # Support both 'condition' (legacy) and 'conditions' (list)
            if 'conditions' in config:
                for cond in config['conditions']:
                    tag = cond.get('tag')
                    operator = cond.get('operator')
                    value = cond.get('value')
                    tag_value = self.tag_manager.get_value(tag)
                    op_func = ALARM_OPERATORS.get(operator)
                    # Only evaluate if tag_value is not None
                    if op_func and tag_value is not None and op_func(tag_value, value):
                        self.trigger_alarm(config, cond)
                        break
                continue
            condition = config.get('condition')
            if not condition:
                print(f"Alarm config missing 'condition': {config}")
                continue
            op_func = ALARM_OPERATORS.get(condition)
            tag_name = config.get('tag')
            tag_value = self.tag_manager.get_value(tag_name)
            # Only evaluate if tag_value is not None
            if op_func and tag_value is not None and op_func(tag_value, config['value']):
                self.trigger_alarm(config)
            else:
                # Alarm condition is not met
                self.clear_alarm(config)

    def trigger_alarm(self, config, cond=None):
        # Add alarm to active list, log, and notify UI
        alarm_name = config['name']
        is_active = any(alarm['name'] == alarm_name for alarm in self.active_alarms)
        if not is_active:
            new_alarm = {
                'name': alarm_name,
                'time': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'message': config.get('description', config.get('name', 'Alarm')),
                'status': 'Active',
                'severity': config.get('severity', 'Info'),
            }
            if cond:
                new_alarm['message'] += f" (Tag {cond.get('tag')} {cond.get('operator')} {cond.get('value')})"
            self.active_alarms.append(new_alarm)
            self.alarm_history.insert(0, new_alarm.copy())
            # Persist to SQL
            try:
                conn_str = get_sqlserver_conn_str()
                with pyodbc.connect(conn_str, autocommit=True) as conn:
                    cursor = conn.cursor()
                    cursor.execute(
                        f"INSERT INTO {ALARM_HISTORY_TABLE} (name, [time], message, status, severity) VALUES (?, ?, ?, ?, ?)",
                        new_alarm['name'], new_alarm['time'], new_alarm['message'], new_alarm['status'], new_alarm['severity']
                    )
            except Exception:
                # Best-effort; still keep JSON fallback
                pass
            self.save_alarm_history()
            print(f"ALARM TRIGGERED: {new_alarm['message']}")
            self.alarm_triggered.emit(new_alarm)

    def clear_alarm(self, config):
        # Remove alarm from active list if condition is cleared
        alarm_name = config['name']
        for alarm in self.active_alarms:
            if alarm['name'] == alarm_name and alarm['status'] == 'Active':
                alarm['status'] = 'Cleared'
                alarm['cleared_time'] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                self.alarm_history.insert(0, alarm.copy())
                # Persist to SQL
                try:
                    conn_str = get_sqlserver_conn_str()
                    with pyodbc.connect(conn_str, autocommit=True) as conn:
                        cursor = conn.cursor()
                        cursor.execute(
                            f"INSERT INTO {ALARM_HISTORY_TABLE} (name, [time], message, status, severity, cleared_time) VALUES (?, ?, ?, ?, ?, ?)",
                            alarm['name'], alarm['time'], alarm['message'], alarm['status'], alarm.get('severity', ''), alarm['cleared_time']
                        )
                except Exception:
                    pass
                self.save_alarm_history()
                print(f"ALARM CLEARED: {alarm['message']}")
                self.alarm_cleared.emit(alarm)
        self.active_alarms = [a for a in self.active_alarms if a['name'] != alarm_name or a['status'] != 'Active']

    def clear_alarm_by_index(self, idx):
        if 0 <= idx < len(self.active_alarms):
            alarm = self.active_alarms[idx]
            self.clear_alarm({'name': alarm['name']})

    def acknowledge_alarm(self, alarm_name):
        for alarm in self.active_alarms:
            if alarm['name'] == alarm_name and alarm['status'] == 'Active':
                alarm['status'] = 'Acknowledged'
                # Update history as well
                for hist_alarm in self.alarm_history:
                    if hist_alarm['name'] == alarm_name and hist_alarm['status'] == 'Active':
                        hist_alarm['status'] = 'Acknowledged'
                        break
                # Persist to SQL as an event row
                try:
                    conn_str = get_sqlserver_conn_str()
                    with pyodbc.connect(conn_str, autocommit=True) as conn:
                        cursor = conn.cursor()
                        cursor.execute(
                            f"INSERT INTO {ALARM_HISTORY_TABLE} (name, [time], message, status, severity) VALUES (?, GETDATE(), ?, ?, ?)",
                            alarm['name'], alarm.get('message', ''), 'Acknowledged', alarm.get('severity', '')
                        )
                except Exception:
                    pass
                self.save_alarm_history()
                break
