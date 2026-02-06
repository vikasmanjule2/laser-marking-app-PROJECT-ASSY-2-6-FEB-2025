import pyodbc
import time
from typing import Optional, Dict, Tuple
from mes_data_viewer_tab_qt import get_sqlserver_conn_str

# Global cache to prevent duplicate logging
_last_log_cache: Dict[Tuple[str, str, str], float] = {}
_duplicate_threshold = 2.0  # seconds - prevent same log within this timeframe

def log_event(source: str, event_type: str, message: str, details: Optional[str] = None, 
              force: bool = False) -> None:
    """Write an event row to SQL Server 'event_log' with duplicate prevention.

    Args:
        source: Event source (e.g., 'VINMarking', 'MESMarking')
        event_type: Type of event (e.g., 'STEP', 'ERROR', 'INFO')
        message: Event message
        details: Optional additional details
        force: If True, bypasses duplicate prevention

    Best-effort: silently ignore errors so UI flow is never blocked.
    """
    global _last_log_cache, _duplicate_threshold
    
    # Create cache key for duplicate detection
    cache_key = (source, event_type, message)
    current_time = time.time()
    
    # Check for duplicates unless forced
    if not force:
        last_logged = _last_log_cache.get(cache_key)
        if last_logged and (current_time - last_logged) < _duplicate_threshold:
            # Skip duplicate log entry
            return
    
    try:
        conn_str = get_sqlserver_conn_str()
        with pyodbc.connect(conn_str, autocommit=True) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO event_log (source, event_type, message, details)
                VALUES (?, ?, ?, ?)
                """,
                source, event_type, message, details or None,
            )
        
        # Update cache with successful log time
        _last_log_cache[cache_key] = current_time
        
        # Clean old cache entries (keep cache size manageable)
        _cleanup_cache()
        
    except Exception:
        # Do not raise; logging must not break app behavior
        pass

def _cleanup_cache():
    """Remove old entries from cache to prevent memory bloat."""
    global _last_log_cache, _duplicate_threshold
    current_time = time.time()
    cutoff_time = current_time - (_duplicate_threshold * 10)  # Keep 10x threshold
    
    # Remove entries older than cutoff
    keys_to_remove = [key for key, timestamp in _last_log_cache.items() 
                      if timestamp < cutoff_time]
    for key in keys_to_remove:
        del _last_log_cache[key]

def set_duplicate_threshold(seconds: float):
    """Configure the duplicate prevention threshold."""
    global _duplicate_threshold
    _duplicate_threshold = max(0.1, seconds)  # Minimum 0.1 seconds

def clear_log_cache():
    """Clear the duplicate prevention cache."""
    global _last_log_cache
    _last_log_cache.clear()


