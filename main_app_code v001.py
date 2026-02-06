# --- NEW CODE: Start modbus poller and share connection ---
io_settings = self.settings.get('io', {})
modbus_settings = self.settings.get('modbus', {})
ip = io_settings.get('ip') or modbus_settings.get('ip')
port = io_settings.get('port') or modbus_settings.get('port', 502)

# Start modbus poller first
self.start_modbus_poller()

# Create ModbusIOUtil using poller's shared connection
if self.modbus_poller and hasattr(self.modbus_poller, 'get_client'):
    modbus_client = self.modbus_poller.get_client()
    client_lock = self.modbus_poller.get_client_lock()
    if modbus_client:
        self.modbus_io = ModbusIOUtil(modbus_client=modbus_client, client_lock=client_lock)
        print("[INFO] ModbusIOUtil sharing UnifiedModbusPoller connection")
    else:
        # Fallback if poller client not ready yet
        self.modbus_io = ModbusIOUtil(ip, port)
        print("[WARNING] Using separate Modbus connection - poller client not ready")
else:
    # Fallback: create standalone connection
    self.modbus_io = ModbusIOUtil(ip, port)
    print("[WARNING] Using separate Modbus connection - poller not available")

# Get poll_interval from settings or use default
auto_mode_poll_interval = self.settings.get('auto_mode_poll_interval', 1.0)
self.auto_mode_controller = AutoModeController(
    self.tag_manager, self.mes_client, self.laser_control, self.camera_control, self.servo_control, self.modbus_io, poll_interval=auto_mode_poll_interval
)
if self.servo_control is None:
    print("[WARNING] Auto mode controller initialized without servo control")
self.auto_mode_controller.signals.alarm_update.connect(self.handle_alarm_callback)