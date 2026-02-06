# Auto Mode Servo Monitor Implementation

## Overview
A servo monitor section has been added to the `AutoModeController` class that receives status updates from the servo control tab UI signals rather than calling servo functions directly. This ensures consistency across the application and avoids duplicate communication with the servo controller.

## Implementation Details

### Signal-Based Architecture

#### Servo Control Tab Signals
The `ServoControlTabQt` class now emits the following signals:
- `servo_status_updated(dict)` - Complete servo status dictionary
- `connection_status_changed(bool)` - Connection status
- `servo_on_status_changed(bool)` - Servo ON/OFF status
- `position_changed(float)` - Current position
- `velocity_changed(float)` - Current velocity
- `state_changed(int, str)` - State number and name
- `error_status_changed(bool, str)` - Error status and message

#### Signal Emission
Signals are emitted in the `update_display()` method of `ServoControlTabQt`:
```python
# Emit signals for external monitoring
self.connection_status_changed.emit(is_connected)
self.servo_on_status_changed.emit(is_servo_on)
self.position_changed.emit(position)
self.velocity_changed.emit(velocity)
self.state_changed.emit(state, state_name)
self.error_status_changed.emit(error_status, error_message)

# Emit complete status dictionary
status_dict = {
    'connected': is_connected,
    'servo_on': is_servo_on,
    'position': position,
    'velocity': velocity,
    'state': state,
    'state_name': state_name,
    'error_status': error_status,
    'error_message': error_message,
    'motion_complete': motion_complete,
    'command_position': cmd_position
}
self.servo_status_updated.emit(status_dict)
```

### Auto Mode Servo Monitor

#### UI Components
The auto mode servo monitor includes:
1. **Connection Status**: Shows if servo controller is connected
2. **Servo ON/OFF Status**: Shows if servo is powered on
3. **Servo State**: Shows current servo state (Ready/Not Ready)
4. **Position Display**: Shows current servo position in mm
5. **Velocity Display**: Shows current servo velocity
6. **Error Status**: Shows if there are any servo errors

#### Methods Added to AutoModeController

##### `create_servo_monitor_ui(parent_widget=None)`
- **Purpose**: Creates a servo monitor UI section for auto mode
- **Returns**: QGroupBox widget containing the servo monitor
- **Features**:
  - Grid layout with status indicators
  - Color-coded status display
  - Manual refresh button
  - Automatic timer-based updates (500ms)

##### `connect_servo_tab_signals(servo_tab)`
- **Purpose**: Connects to servo control tab signals for status updates
- **Parameters**: `servo_tab` - Reference to ServoControlTabQt instance
- **Features**:
  - Connects to `servo_status_updated` signal
  - Logs connection status
  - Handles missing servo tab gracefully

##### `_on_servo_status_updated(status_dict)`
- **Purpose**: Handles servo status updates from servo control tab
- **Parameters**: `status_dict` - Complete servo status dictionary
- **Features**:
  - Updates internal status cache
  - Triggers UI updates
  - Error handling for status updates

##### `_update_auto_servo_status()`
- **Purpose**: Updates auto mode servo status display
- **Features**:
  - Uses cached status data
  - Updates all UI indicators
  - Color-coded status display
  - Comprehensive error handling

##### `_refresh_auto_servo_status()`
- **Purpose**: Manual refresh of auto mode servo status
- **Features**:
  - Triggers immediate status update
  - Logs manual refresh action

##### `get_servo_status_for_auto_mode()`
- **Purpose**: Get current servo status for auto mode operations
- **Returns**: Status dictionary or None
- **Features**:
  - Returns cached status if available
  - Fallback to direct servo controller calls
  - Error handling for status retrieval

### Status Cache System

#### Internal Status Cache
The auto mode controller maintains a status cache:
```python
self.auto_servo_status_cache = {
    'connected': False,
    'servo_on': False,
    'position': 0.0,
    'velocity': 0.0,
    'state': 0,
    'state_name': 'Unknown',
    'error_status': False,
    'error_message': 'None'
}
```

#### Cache Updates
- **Source**: Servo control tab signals
- **Frequency**: Every 500ms (same as servo tab updates)
- **Thread Safety**: Qt signal system ensures thread-safe updates

### Integration with Existing Logic

#### Updated Methods
The following existing methods now use cached status:

##### `_check_servo_ready()`
- **Before**: Direct calls to `servo_controller.is_connected`, `servo_controller.is_servo_on`, `servo_controller.get_state()`
- **After**: Uses cached status from signals, with fallback to direct calls
- **Benefits**: Reduced servo communication, faster response

##### `_check_servo_status_before_move(operation_name)`
- **Before**: Direct calls to `servo_controller.get_error_status()`
- **After**: Uses cached error status, with fallback to direct calls
- **Benefits**: Consistent error checking, reduced communication overhead

### Usage Example

#### Setup in Main Application
```python
# Create auto mode controller
auto_controller = AutoModeController(...)

# Create servo monitor UI
servo_monitor_widget = auto_controller.create_servo_monitor_ui()

# Connect to servo control tab signals
auto_controller.connect_servo_tab_signals(servo_tab_instance)

# Add servo monitor to main UI
main_layout.addWidget(servo_monitor_widget)
```

#### Status Monitoring
```python
# Get current servo status for auto mode operations
status = auto_controller.get_servo_status_for_auto_mode()
if status and status['connected'] and status['servo_on']:
    # Servo is ready for operations
    pass
```

### Benefits

1. **Consistency**: All servo status comes from the same source (servo control tab)
2. **Efficiency**: Reduces duplicate communication with servo controller
3. **Real-time Updates**: Status updates every 500ms automatically
4. **Error Handling**: Graceful handling of missing servo controller or communication errors
5. **Thread Safety**: Qt signal system ensures thread-safe updates
6. **Fallback Support**: Direct servo calls as backup if signals are unavailable

### Error Handling

#### Graceful Degradation
- If servo control tab is not available, falls back to direct servo controller calls
- If signals are not connected, continues to work with cached data
- If servo controller is not available, shows appropriate status indicators

#### Exception Safety
- All signal handlers include try-catch blocks
- UI updates are protected from exceptions
- Status cache updates are error-safe

### Visual Design

#### Status Indicators
- **Green**: Normal operation (Connected, ON, Ready, No Errors)
- **Red**: Issues (Disconnected, OFF, Not Ready, Errors)
- **Orange**: Unknown status
- **Gray**: Not available

#### Layout
- **Grid Layout**: 3x2 grid for status indicators
- **Compact Design**: Fits well with existing auto mode UI
- **Consistent Styling**: Matches application theme

### Future Enhancements

Potential additions to the auto mode servo monitor:
- Position history tracking
- Velocity trend analysis
- Error log with timestamps
- Alarm thresholds for position/velocity
- Integration with auto mode decision logic
- Export functionality for status data 