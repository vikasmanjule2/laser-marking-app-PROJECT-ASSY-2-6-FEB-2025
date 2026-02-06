# Modbus Implementation Selection Guide

This guide explains the new modbus implementation selection feature that allows you to choose between Python and C++ modbus polling implementations.

## Overview

The application now supports three modbus polling modes:

1. **Auto (C++ with Python fallback)** - Default mode that tries C++ first, falls back to Python if C++ fails
2. **Python Only** - Uses pure Python implementation only
3. **C++ Only** - Uses C++ service only (may fail if service is unavailable)

## Features

### Resilient Operation
- The app continues to work even if the C++ modbus service fails
- Automatic fallback from C++ to Python implementation
- Real-time status display showing which implementation is active

### Configuration Options
- Implementation selection via Settings dialog
- Configurable C++ service host and port
- Adjustable poll interval
- Service availability testing

## How to Use

### 1. Access Settings
- Go to **File → Settings** in the main application
- Click on the **Modbus** tab

### 2. Choose Implementation
Select one of the three options:

- **Auto (C++ with Python fallback)** - Recommended for production
- **Python Only** - Use when C++ service is not available
- **C++ Only** - Use when you specifically need C++ performance

### 3. Configure C++ Service (if using C++ or Auto)
- **Service Host**: Default is `127.0.0.1`
- **Service Port**: Default is `15020`
- Click **Test C++ Service** to verify connectivity

### 4. Set Poll Interval
- Adjust the polling frequency (default: 1.0 seconds)
- Lower values = more frequent updates but higher CPU usage

### 5. Apply Settings
- Click **Apply** to save and restart the modbus poller
- The status will update automatically

## Status Monitoring

### Main Application Status
- Look at the bottom status bar for "Modbus: [Status]"
- Status updates every 5 seconds
- Possible statuses:
  - `Python` - Using Python implementation
  - `C++` - Using C++ implementation
  - `Not Started` - Modbus poller not initialized
  - `Unknown` - Status unknown

### Settings Dialog Status
- The Modbus tab shows current C++ service availability
- Click "Test C++ Service" to check connectivity

## Implementation Details

### Python Implementation
- Pure Python modbus TCP client
- Supports coils and holding registers
- Efficient batch reading for consecutive addresses
- Automatic reconnection on errors
- No external dependencies beyond standard library

### C++ Implementation
- High-performance C++ modbus service
- Uses libmodbus library
- JSON-over-TCP communication protocol
- Runs as separate service process
- Requires `ModbusPollerService.exe` to be running

### Fallback Logic
When using "Auto" mode:
1. Try to connect to C++ service
2. If C++ service is available, use it
3. If C++ service fails, automatically switch to Python
4. Continue monitoring and retry C++ if it becomes available

## Troubleshooting

### C++ Service Not Available
- Ensure `ModbusPollerService.exe` is running
- Check that the service host/port settings are correct
- Verify firewall settings allow the connection
- Use "Python Only" mode as a workaround

### Python Implementation Issues
- Check network connectivity to the modbus device
- Verify IP address and port settings
- Ensure the modbus device is powered on and accessible

### Performance Considerations
- C++ implementation is faster for high-frequency polling
- Python implementation is more reliable for network issues
- Auto mode provides the best balance of performance and reliability

## File Structure

```
├── python_modbus_poller.py      # Pure Python implementation
├── unified_modbus_poller.py     # Unified poller with selection logic
├── modbus_poller.py             # Original C++ wrapper (deprecated)
├── cpp_modbus_poller/           # C++ service source code
│   ├── ModbusPollerService.cpp
│   ├── CMakeLists.txt
│   └── README.md
└── test_modbus_selection.py     # Test script
```

## Testing

Run the test script to verify all implementations work:

```bash
python test_modbus_selection.py
```

This will test all three modes and show the status and tag values for each.

## Migration from Old System

If you were using the old `modbus_poller.py`:
1. The new system is backward compatible
2. Settings will automatically use "Auto" mode
3. No changes needed to existing configurations
4. The app will be more resilient to C++ service failures 