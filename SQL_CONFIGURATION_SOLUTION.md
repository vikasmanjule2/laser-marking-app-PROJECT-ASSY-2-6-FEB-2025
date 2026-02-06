# SQL Server Configuration Solution

## Problem
When deploying the .exe file to another PC, the SQL connection fails because the `settings.json` file contains hardcoded server names that don't exist on the target machine.

## Solution
The solution implements a SQL configuration dialog that appears when database connection fails during login. This allows users to configure SQL Server settings at runtime.

## How It Works

### 1. SQL Configuration Dialog (`sql_config_dialog.py`)
- **Auto-detection**: Automatically detects available SQL Server instances on the local machine
- **Connection Testing**: Tests the connection before saving settings
- **Database Creation**: Offers to create the database if it doesn't exist
- **Settings Persistence**: Saves new settings to `settings.json`

### 2. Database Utilities (`database_utils.py`)
- **Centralized Connection**: Provides a centralized function to get connection strings
- **Always Fresh**: Always reads the latest settings from `settings.json`
- **Error Handling**: Provides fallback connection strings if settings are corrupted

### 3. Login Integration (`login_dialog_qt.py`)
- **Failure Detection**: Detects database connection failures during login
- **User Prompt**: Asks user if they want to configure SQL settings
- **Auto-Retry**: Automatically retries login after successful configuration

### 4. Main App Integration (`main_app_qt.py`)
- **Settings Reload**: Reloads settings after successful login to use updated database configuration
- **Runtime Usage**: All database operations use the updated settings

## Features

### SQL Server Instance Detection
The dialog automatically detects SQL Server instances using:
- PowerShell registry queries
- Common default instances (localhost, SQLEXPRESS, etc.)
- Current machine name variations

### Connection Testing
- Tests connection to master database first
- Tests connection to target database
- Offers to create database if it doesn't exist
- Shows detailed error messages

### User-Friendly Interface
- Modern, styled UI with clear feedback
- Progress indicators during connection testing
- Color-coded status messages
- Intuitive form layout

## Usage

### For End Users
1. Launch the application
2. If database connection fails during login, a dialog will appear
3. Click "Yes" to configure SQL Server settings
4. Enter your SQL Server details:
   - **Server**: Select from detected instances or enter manually
   - **Database**: Enter database name (default: MESDB3)
   - **Username**: Enter SQL username (default: sa)
   - **Password**: Enter SQL password
5. Click "Test Connection" to verify settings
6. Click "Save & Continue" to save and proceed with login

### For Developers
The solution provides these utility functions:

```python
from database_utils import (
    get_sqlserver_conn_str,      # Get connection string
    test_database_connection,    # Test if connection works
    ensure_database_exists,      # Ensure database exists
    get_database_settings,       # Get current settings
    update_database_settings     # Update settings
)
```

## Files Modified/Created

### New Files
- `sql_config_dialog.py` - SQL configuration dialog
- `database_utils.py` - Centralized database utilities
- `test_sql_config.py` - Test script for the solution

### Modified Files
- `login_dialog_qt.py` - Added SQL config dialog integration
- `main_app_qt.py` - Added settings reload after login

## Testing

Run the test script to verify the solution:
```bash
python test_sql_config.py
```

## Deployment

When creating the .exe file:
1. Include all new Python files in the build
2. The solution will automatically handle SQL configuration on target machines
3. Users can configure SQL settings without manual file editing

## Benefits

1. **No Manual Configuration**: Users don't need to edit `settings.json` manually
2. **Cross-Machine Compatibility**: Works on any PC with SQL Server
3. **User-Friendly**: Simple dialog interface for configuration
4. **Automatic Detection**: Finds SQL Server instances automatically
5. **Error Recovery**: Handles connection failures gracefully
6. **Runtime Updates**: Settings are applied immediately without restart

## Troubleshooting

### Common Issues
1. **SQL Server not installed**: Install SQL Server or SQL Server Express
2. **Wrong credentials**: Verify username/password in SQL Server
3. **Firewall blocking**: Ensure SQL Server port (1433) is open
4. **ODBC Driver missing**: Install "ODBC Driver 17 for SQL Server"

### Error Messages
- "Cannot open database": Database doesn't exist (dialog will offer to create it)
- "Login failed": Wrong username/password
- "Server not found": SQL Server not running or wrong server name
- "Connection timeout": Network or firewall issues
