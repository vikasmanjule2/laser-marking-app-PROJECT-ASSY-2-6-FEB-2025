# Servo Bypass Implementation

## Overview
Servo bypass functionality has been implemented in both `ManualMarkingLivePanel` and `AutoModeController` to allow skipping servo operations during testing or maintenance.

## ManualMarkingLivePanel Implementation

### UI Components
- **Checkbox**: `servo_bypass_check` - User interface control for enabling/disabling servo bypass
- **Attribute**: `servo_bypass_check_mode` - Internal state tracking the bypass mode

### Implementation Details
- **Location**: `plant_layout_ui_qt.py` lines 3389-3431
- **UI Setup**: Checkbox is added to the retentive row with other bypass controls
- **State Management**: Uses `getattr(self, 'servo_bypass_check_mode', False)` to check bypass state

### Affected Methods
1. **`_after_marking_done_for_cross()`** (lines 4363-4383)
   - Checks `servo_bypass_check_mode` before servo movement
   - Skips servo move and cutting if bypass is enabled
   - Emits status messages: "Servo bypass mode active, skipping servo move" and "Servo bypass mode active, skipping cutting"

2. **`_after_marking_done_for_ok()`** (lines 4394-4414)
   - Same bypass logic as cross marking
   - Skips servo move and cutting if bypass is enabled
   - Emits same status messages

### Behavior
- When bypass is enabled: Servo movement and cutting are skipped, but the sequence continues
- When bypass is disabled: Normal servo operations proceed
- Status messages are logged to inform the user of bypass activity

## AutoModeController Implementation

### New Attributes
- **`servo_bypass`**: Boolean attribute to track servo bypass state (default: False)

### Implementation Details
- **Location**: `auto_mode_controller.py`
- **Initialization**: Added in `__init__()` method alongside `camera_bypass`

### Affected Methods
1. **`_move_servo_to_position(position_name)`** (lines 209-257)
   - Checks `servo_bypass` at the beginning of the method
   - Skips servo movement if bypass is enabled
   - Returns `True` to continue the sequence
   - Logs status: "Servo bypass mode active, skipping move to {position_name}"

2. **`move_servo_forward()`** (lines 518-562)
   - Checks `servo_bypass` before laser marking check
   - Skips forward movement if bypass is enabled
   - Returns `True` to continue the sequence
   - Logs status: "Servo bypass mode active, skipping forward move"

3. **`move_servo_absolute(pos)`** (lines 563-606)
   - Checks `servo_bypass` before laser marking check
   - Skips absolute movement if bypass is enabled
   - Returns `True` to continue the sequence
   - Logs status: "Servo bypass mode active, skipping absolute move to {pos}"

4. **`move_servo_back()`** (lines 607-639)
   - Checks `servo_bypass` before servo status check
   - Skips home movement if bypass is enabled
   - Returns `True` to continue the sequence
   - Logs status: "Servo bypass mode active, skipping home move"

### New Method
- **`set_servo_bypass(value)`** (lines 1945-1949)
   - Sets the servo bypass mode
   - Converts input to boolean
   - Logs status change
   - Emits debug callback with bypass state

### Behavior
- When bypass is enabled: All servo operations are skipped, but the auto mode sequence continues
- When bypass is disabled: Normal servo operations proceed with full status checking
- Status and debug messages are logged to inform the user of bypass activity
- Returns `True` from bypassed operations to ensure sequence continuity

## Usage

### Manual Mode
1. Check the "Servo bypass" checkbox in the ManualMarkingLivePanel UI
2. Servo operations will be skipped during manual marking sequences
3. Status messages will indicate bypass activity

### Auto Mode
1. Set servo bypass programmatically: `auto_controller.set_servo_bypass(True)`
2. All servo operations in auto mode will be skipped
3. Status and debug messages will indicate bypass activity

## Benefits
- **Testing**: Allows testing of laser marking and camera operations without servo movement
- **Maintenance**: Enables maintenance procedures without servo interference
- **Debugging**: Helps isolate issues between servo and other system components
- **Safety**: Provides a safe way to test system functionality without physical movement

## Consistency
Both implementations follow the same pattern:
- Check bypass state at the beginning of servo operations
- Skip operations if bypass is enabled
- Log appropriate status messages
- Return success to continue the sequence
- Maintain system stability and user feedback 