# Database Utilities Migration Guide

## Current Situation
Your app has multiple files using `get_sqlserver_conn_str()` from different modules:
- `mes_data_viewer_tab_qt.py`
- `mes_client_qt.py` 
- `label_design_tab_qt.py`
- `alarm_manager_qt.py`
- `auto_mode_controller.py`
- And many more...

## Migration Strategy (Optional - For Future Enhancement)

### Option 1: Keep Everything As-Is (Recommended)
**No changes needed!** The SQL configuration dialog will work with your existing code because:
- It updates `settings.json` directly
- All existing `get_sqlserver_conn_str()` functions read from `settings.json`
- When settings are updated, all parts of your app automatically use the new settings

### Option 2: Gradual Migration (Optional Enhancement)
If you want to use the new centralized database utilities for better error handling, you can gradually update files:

#### Step 1: Update Import Statements
Replace:
```python
from mes_data_viewer_tab_qt import get_sqlserver_conn_str
```

With:
```python
from database_utils import get_sqlserver_conn_str
```

#### Step 2: Files to Update (Optional)
You can update these files one by one:

1. **mes_client_qt.py**
```python
# Replace line 11:
def get_sqlserver_conn_str():
    with open(SETTINGS_FILE, 'r') as f:
        settings = json.load(f)
    db = settings['database']
    return (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={db['server']};DATABASE={db['name']};UID={db['username']};PWD={db['password']}"
    )

# With:
from database_utils import get_sqlserver_conn_str
```

2. **label_design_tab_qt.py**
```python
# Replace lines 14-21:
def get_sqlserver_conn_str():
    with open(SETTINGS_FILE, 'r') as f:
        settings = json.load(f)
    db = settings['database']
    return (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={db['server']};DATABASE={db['name']};UID={db['username']};PWD={db['password']}"
    )

# With:
from database_utils import get_sqlserver_conn_str
```

3. **mes_data_viewer_tab_qt.py**
```python
# Replace lines 9-16:
def get_sqlserver_conn_str():
    with open(SETTINGS_FILE, 'r') as f:
        settings = json.load(f)
    db = settings['database']
    return (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={db['server']};DATABASE={db['name']};UID={db['username']};PWD={db['password']}"
    )

# With:
from database_utils import get_sqlserver_conn_str
```

## Benefits of Migration (Optional)

### Before Migration:
- Each file has its own `get_sqlserver_conn_str()` function
- If `settings.json` is corrupted, each file might handle errors differently
- No centralized error handling

### After Migration:
- Single source of truth for database connection
- Consistent error handling across all files
- Better fallback mechanisms
- Easier to maintain and debug

## Testing After Migration

### Test 1: Verify All Database Operations Work
```python
# Test that all your existing database operations still work:
from database_utils import get_sqlserver_conn_str
conn_str = get_sqlserver_conn_str()
print("Connection string:", conn_str)
```

### Test 2: Verify SQL Config Dialog Updates All Parts
1. Change SQL settings via the dialog
2. Verify that all parts of your app use the new settings
3. Test database operations in different tabs/modules

## Rollback Plan

If you encounter any issues after migration:
1. Simply revert the import statements back to the original
2. The SQL configuration dialog will still work
3. All functionality will be preserved

## Recommendation

**Start with Option 1 (no changes)** - The SQL configuration dialog will work perfectly with your existing code. You can always migrate to Option 2 later if you want the enhanced error handling and centralized management.
