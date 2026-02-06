# Auto Mode Implementation for Laser Marking System

## Overview

The auto mode implementation provides a complete automated workflow for laser marking operations with advanced data processing and sequential device control. It integrates MES data retrieval, processing, laser marking, camera verification, and servo positioning in a coordinated sequence.

## Key Features

### 1. Complete Workflow Implementation
The auto mode implements the exact logic you requested:

1. **Home Position**: Servo moves to home position (near laser mark)
2. **MES Data Retrieval**: Gets latest data from MES system via TCP socket
3. **MES Data Processing**: Filters, trims, and processes MES data for laser marking
4. **Laser Marking Sequence**:
   - Step 1: Change program
   - Step 2: Send processed data to laser
   - Step 3: Verify data was sent properly
   - Step 4: Execute print command
5. **Camera Capture Sequence**:
   - Step 1: Select camera
   - Step 2: Trigger camera
   - Step 3: Get captured data
6. **Data Comparison**: Compares processed MES data with camera result
7. **Result Marking**: 
   - If match: Marks as OK
   - If mismatch: Marks X (cross)
8. **Cutting Position**: Servo moves to cutting position

### 2. Advanced MES Data Processing
Comprehensive data filtering and trimming capabilities:

#### Basic Processing:
- **Trim Whitespace**: Remove leading/trailing spaces
- **Remove Special Characters**: Filter out unwanted characters
- **Length Limiting**: Set maximum data length
- **Prefix/Suffix Removal**: Remove specific prefixes/suffixes

#### Custom Filters:
- **Regex-based filtering**: Advanced pattern matching
- **Replace operations**: Find and replace patterns
- **Remove operations**: Remove matching patterns
- **Extract operations**: Extract specific data portions

#### Data Extraction:
- **Start/End Markers**: Extract data between markers
- **Regex Patterns**: Extract using regular expressions
- **Field Separators**: Extract specific fields (CSV-like)

### 3. Sequential Device Control

#### Laser Sequence (4 Steps):
1. **Change Program**: Switch to appropriate laser program
2. **Send Data**: Transmit processed MES data to laser
3. **Verify Data**: Confirm data was received correctly
4. **Print Laser**: Execute the marking operation

#### Camera Sequence (3 Steps):
1. **Select Camera**: Choose appropriate camera
2. **Trigger Camera**: Activate camera capture
3. **Get Data**: Retrieve captured image/data

### 4. Configurable Commands
All device commands are fully configurable through the UI:

#### Laser Commands:
- `mark_ok`: Command to mark OK result
- `mark_ng`: Command to mark NG result  
- `mark_x`: Command to mark X (cross)
- `print`: Command to execute marking
- `start`: Command to start laser
- `stop`: Command to stop laser

#### Laser Sequence Commands:
- `change_program`: Command to change laser program
- `send_data`: Command to send data to laser
- `verify_data`: Command to verify data transmission
- `print_laser`: Command to execute print
- `wait_between_commands`: Delay between sequence steps

#### Camera Commands:
- `capture`: Command to trigger camera capture
- `read`: Command to read captured result
- `trigger`: Alternative trigger command

#### Camera Sequence Commands:
- `select_camera`: Command to select camera
- `trigger_camera`: Command to trigger camera
- `get_data`: Command to get captured data
- `wait_between_commands`: Delay between sequence steps

#### Servo Positions:
- `home`: Home position (0.0mm)
- `mark`: Marking position (50.0mm)
- `cut`: Cutting position (100.0mm)

### 5. Comprehensive UI
- **Auto Mode Tab**: Dedicated tab with full control and monitoring
- **Configuration Dialog**: Easy-to-use settings interface
- **MES Data Processing Dialog**: Advanced data filtering configuration
- **Real-time Status**: Live updates of current operation
- **Statistics**: Cycle counts, success rates, failure tracking
- **Logging**: Detailed operation log with timestamps
- **Test Functionality**: Test data processing with sample data

## File Structure

### Core Implementation Files:
- `auto_mode_controller.py`: Main logic controller with sequential commands
- `auto_mode_config_dialog.py`: Configuration UI for all settings
- `auto_mode_tab.py`: Main auto mode interface with monitoring
- `mes_data_processor.py`: Advanced MES data processing engine
- `mes_data_processing_dialog.py`: MES data processing configuration UI
- `laser_camera_control.py`: Device controllers (socket-based)
- `servo_control.py`: Servo motion controller

### Integration:
- `main_app.py`: Main application with auto mode integration

## Usage Instructions

### 1. Starting Auto Mode
1. Navigate to the "Auto Mode" tab
2. Click "Configure" to set up commands and sequences
3. Configure MES data processing if needed
4. Click "Start Auto Mode" to begin operation

### 2. Configuration
1. Go to "Auto Mode" → "Configure Auto Mode" in the menu
2. Set all required laser commands and sequence
3. Set all required camera commands and sequence
4. Configure servo positions
5. Set timing parameters
6. Configure MES data processing rules
7. Save configuration

### 3. MES Data Processing Configuration
1. In the configuration dialog, go to "MES Data Processing" section
2. Enable/disable processing features
3. Set basic processing options (trim, length limits, etc.)
4. Add custom filters for specific data patterns
5. Configure data extraction if needed
6. Test processing with sample data
7. Save configuration

### 4. Monitoring
- **Status**: Real-time operation status with step-by-step details
- **Statistics**: Cycle counts and success rates
- **Current Cycle**: Live step-by-step information
- **Device Status**: Connection status of all devices
- **Log**: Detailed operation log with timestamps

### 5. Control
- **Start/Stop**: Control auto mode operation
- **Reset Counters**: Clear statistics
- **Clear Log**: Clear operation log
- **Test Processing**: Test MES data processing with sample data

## Configuration Options

### Default Configuration:
```json
{
  "laser_commands": {
    "mark_ok": "MARK_OK",
    "mark_ng": "MARK_NG", 
    "mark_x": "MARK_X",
    "print": "PRINT",
    "start": "START",
    "stop": "STOP"
  },
  "laser_sequence": {
    "change_program": "CHANGE_PROGRAM",
    "send_data": "SEND_DATA",
    "verify_data": "VERIFY_DATA",
    "print_laser": "PRINT_LASER",
    "wait_between_commands": 0.5
  },
  "camera_commands": {
    "capture": "CAPTURE",
    "read": "READ",
    "trigger": "TRIGGER"
  },
  "camera_sequence": {
    "select_camera": "SELECT_CAMERA",
    "trigger_camera": "TRIGGER_CAMERA",
    "get_data": "GET_DATA",
    "wait_between_commands": 0.3
  },
  "servo_positions": {
    "home": 0.0,
    "mark": 50.0,
    "cut": 100.0
  },
  "mes_data_processing": {
    "enabled": true,
    "trim_whitespace": true,
    "remove_special_chars": false,
    "max_length": 50,
    "prefix_remove": "",
    "suffix_remove": "",
    "custom_filters": [
      {
        "name": "Remove Extra Spaces",
        "enabled": true,
        "type": "replace",
        "find": "\\s+",
        "replace": " ",
        "description": "Replace multiple spaces with single space"
      },
      {
        "name": "Remove Line Breaks",
        "enabled": true,
        "type": "replace",
        "find": "\\n|\\r",
        "replace": "",
        "description": "Remove line breaks and carriage returns"
      }
    ],
    "data_extraction": {
      "enabled": false,
      "start_marker": "",
      "end_marker": "",
      "regex_pattern": "",
      "field_separator": ",",
      "field_index": 0
    }
  },
  "cycle_delay": 2.0,
  "timeout": 10.0
}
```

### Customization:
- All commands can be customized for your specific devices
- Sequential timing can be adjusted for optimal performance
- MES data processing can handle any data format
- Servo positions can be adjusted to match your setup

## Device Integration

### MES Client:
- Retrieves latest data from MES system via TCP socket
- Handles connection and data formatting
- Supports real-time data updates

### Laser Controller:
- Socket-based communication
- Sequential command execution
- Data verification capabilities
- Program switching support

### Camera Controller:
- Socket-based communication  
- Sequential capture operations
- Data retrieval capabilities
- Multi-camera support

### Servo Controller:
- Motion control for positioning
- Supports absolute positioning
- Handles movement coordination
- Safety limit enforcement

## Error Handling

### Comprehensive Error Management:
- Connection failures
- Device timeouts
- Data validation errors
- Motion control errors
- Communication errors
- Sequence execution errors

### Recovery Mechanisms:
- Automatic retry logic
- Graceful error handling
- Status reporting
- Alarm generation
- Step-by-step error tracking

## Safety Features

### Operational Safety:
- Emergency stop capability
- Motion limits enforcement
- Device status monitoring
- Error state handling
- Sequence validation

### Data Safety:
- Input validation
- Data sanitization
- Error logging
- State persistence
- Processing verification

## Performance Optimization

### Timing Control:
- Configurable cycle delays
- Device-specific timeouts
- Sequence timing optimization
- Motion coordination
- Process optimization

### Resource Management:
- Efficient threading
- Memory management
- Connection pooling
- Resource cleanup
- Processing optimization

## Troubleshooting

### Common Issues:
1. **Device Connection**: Check IP addresses and ports
2. **Command Format**: Verify command strings match device requirements
3. **Sequence Timing**: Adjust delays between commands
4. **Data Processing**: Test MES data processing with sample data
5. **Position Errors**: Verify servo position values

### Debug Tools:
- Detailed logging with step-by-step information
- Status monitoring for each device
- Error reporting with context
- Configuration validation
- Test processing functionality

## Future Enhancements

### Potential Improvements:
- Advanced camera image processing
- Machine learning for quality detection
- Remote monitoring capabilities
- Data analytics and reporting
- Integration with additional devices
- Advanced data processing algorithms
- Real-time data visualization

## Support

For technical support or questions about the auto mode implementation, refer to the system documentation or contact the development team. 