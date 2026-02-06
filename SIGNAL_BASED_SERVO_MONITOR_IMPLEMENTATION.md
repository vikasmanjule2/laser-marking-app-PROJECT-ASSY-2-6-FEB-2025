# Signal-Based Servo Monitor Implementation

## Overview
A comprehensive signal-based servo monitoring system has been implemented across the application to avoid duplicate communication with the servo controller and ensure consistency. Both the `ManualMarkingLivePanel` and `AutoModeUIQt` now receive servo status updates from the `ServoControlTabQt` signals instead of calling servo functions directly.

## Architecture

### Signal-Based Communication Flow
```
ServoControlTabQt (Signal Emitter)
    ↓ (servo_status_updated signal)
ManualMarkingLivePanel (Signal Receiver)
    ↓ (cached status)
Manual Mode Operations

ServoControlTabQt (Signal Emitter)
    ↓ (servo_status_updated signal)
AutoModeUIQt (Signal Receiver)
    ↓ (cached status)
Auto Mode UI Display
```

## Implementation Details

### 1. Servo Control Tab Signals

#### Signal Definitions
The `ServoControlTabQt` class now emits the following signals:
- `servo_status_updated(dict)` - Complete servo status dictionary
- `connection_status_changed(bool)` - Connection status
- `servo_on_status_changed(bool)` - Servo ON/OFF status
- `position_changed(float)` - Current position
- `velocity_changed(float)` - Current velocity
- `state_changed(int, str)` - State number and name
- `error_status_changed(bool, str)` - Error status and message

#### Signal Emission
The `update_display()` method in `ServoControlTabQt` now emits signals with complete status data:
```python
def update_display(self):
    # ... existing display update code ...
    
    # Emit complete status dictionary
    status_dict = {
        'connected': self.servo_control.is_connected,
        'servo_on': self.servo_control.is_servo_on,
        'position': position,
        'velocity': velocity,
        'state': state,
        'state_name': state_name,
        'error_status': error_status,
        'error_message': error_message
    }
    self.servo_status_updated.emit(status_dict)
```

### 2. Manual Marking Panel Implementation

#### UI Components Added
- **Servo Monitor Section**: Added to `ManualMarkingLivePanel` after the retentive row
- **Status Indicators**: Connection, Servo ON/OFF, State, Position, Velocity, Error
- **Real-time Updates**: Timer-based updates every 500ms
- **Manual Refresh**: "Refresh Servo Status" button

#### Signal Connection
```python
def connect_servo_tab_signals(self, servo_tab):
    """Connect to servo control tab signals for status updates"""
    if servo_tab and hasattr(servo_tab, 'servo_status_updated'):
        servo_tab.servo_status_updated.connect(self._on_servo_status_updated)
```

#### Status Cache
```python
self.manual_servo_status_cache = {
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

#### Updated Servo Ready Check
```python
def _check_servo_ready(self):
    """Check if servo is ready for operation - uses cached status from signals"""
    if hasattr(self, 'manual_servo_status_cache'):
        status = self.manual_servo_status_cache
        if status['connected'] and status['servo_on'] and status['state'] == 1:
            return True
        return False
    # Fallback to direct servo controller calls
    # ... existing fallback logic ...
```

### 3. Auto Mode UI Implementation

#### Servo Monitor UI Creation
The `AutoModeUIQt` class now includes a complete servo monitor section:
- **Servo Monitor Section**: Added to the auto mode UI after the status table
- **Status Indicators**: Connection, Servo ON/OFF, State, Position, Velocity, Error
- **Real-time Updates**: Timer-based updates every 500ms
- **Manual Refresh**: "Refresh Servo Status" button

#### Signal Connection
```python
def connect_servo_tab_signals(self, servo_tab):
    """Connect to servo control tab signals for status updates"""
    if servo_tab and hasattr(servo_tab, 'servo_status_updated'):
        servo_tab.servo_status_updated.connect(self._on_servo_status_updated)
```

#### Status Cache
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

#### Servo Monitor Methods
```python
def _on_servo_status_updated(self, status_dict):
    """Handle servo status updates from servo control tab"""
    # Update internal status cache and trigger UI update

def _update_servo_status(self):
    """Update servo status display in real-time"""
    # Update all status indicators with cached data

def _refresh_servo_status(self):
    """Manual refresh of servo status"""
    # Trigger manual status update

def get_servo_status_for_auto_mode(self):
    """Get current servo status for auto mode operations"""
    # Return cached status or fallback to direct servo calls
```

### 4. Main Application Signal Connection

#### Automatic Signal Wiring
The main application automatically connects signals during tab creation:
```python
def _connect_servo_signals_to_manual_panel(self):
    """Connect servo control tab signals to manual marking panel and auto mode UI"""
    # Find servo control tab
    # Connect signals to manual marking panel
    # Connect signals to auto mode UI
    # Connect signals to auto monitor tab (if exists)
```

## Benefits

### 1. Consistency
- All servo status information comes from a single source (ServoControlTabQt)
- No duplicate communication with the servo controller
- Consistent status across all UI components

### 2. Performance
- Reduced servo controller communication overhead
- Cached status data for immediate access
- Efficient signal-based updates

### 3. Reliability
- Centralized error handling in ServoControlTabQt
- Graceful fallback to direct servo calls if signals unavailable
- Robust error handling throughout the system

### 4. Maintainability
- Single point of truth for servo status
- Easy to modify servo communication logic
- Clear separation of concerns

## Error Handling

### Graceful Degradation
- If signals are not available, fallback to direct servo controller calls
- If servo controller is not available, show appropriate status messages
- Comprehensive exception handling at all levels

### Status Display
- Color-coded status indicators (Green: OK, Red: Error, Orange: Unknown, Gray: N/A)
- Real-time error status updates
- Manual refresh capability

## Usage

### Manual Mode
1. Servo monitor automatically updates every 500ms
2. Manual refresh button for immediate updates
3. Status used for servo ready checks before operations

### Auto Mode UI
1. Servo monitor integrated into auto mode UI
2. Real-time status display during auto operations
3. Manual refresh capability for immediate updates

### Signal Connection
- Automatic connection during application startup
- Manual connection available if needed
- Robust error handling for connection failures

## File Structure

### Modified Files
- `servo_control_tab_qt.py` - Added signal definitions and emission
- `plant_layout_ui_qt.py` - Added servo monitor to ManualMarkingLivePanel
- `auto_mode_ui_qt.py` - Added servo monitor to AutoModeUIQt
- `main_app_qt.py` - Added automatic signal connection logic

### Removed Implementation
- `auto_mode_controller.py` - Removed servo monitor UI methods (moved to UI file)

## Future Enhancements

### Potential Improvements
1. **Position History**: Add position trend graphs
2. **Velocity Monitoring**: Add velocity trend analysis
3. **Error Logging**: Enhanced error logging with timestamps
4. **Alarm Integration**: Integrate servo errors with alarm system
5. **Export Functionality**: Export servo status data for analysis

### Extensibility
- Easy to add new status parameters
- Modular signal system for additional components
- Scalable architecture for future servo controllers

## Conclusion

The signal-based servo monitor implementation provides a robust, efficient, and maintainable solution for servo status monitoring across the entire application. By centralizing servo communication and using Qt signals for status distribution, the system achieves consistency, performance, and reliability while maintaining the existing business logic unchanged.

The implementation correctly places the servo monitor UI in the appropriate UI files (`auto_mode_ui_qt.py` and `plant_layout_ui_qt.py`) rather than in the controller files, ensuring proper separation of concerns between UI and business logic. 