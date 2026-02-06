# Performance Optimization Guide

## Overview
This guide explains the performance optimizations implemented to resolve hanging and lagging issues in the Laser Marking application.

## Issues Identified and Fixed

### 1. Excessive UI Update Loops
**Problem**: Multiple `after()` calls running simultaneously with short intervals (100ms, 500ms, 1000ms)
- Tag monitor updates every 1000ms
- Status updates every 3000-5000ms  
- Banner scrolling every 100ms
- Alarm checks every 1000ms

**Solution**: Centralized performance optimizer that:
- Manages all UI updates through a single queue
- Controls update frequency and priority
- Prevents UI thread blocking
- Limits concurrent updates

### 2. Threading Issues
**Problem**: Multiple threads running simultaneously without proper coordination
- Modbus polling, MES client, auto mode controller all running in separate threads
- Potential thread contention and resource conflicts

**Solution**: 
- Optimized thread management
- Reduced thread contention
- Better resource coordination
- Controlled thread lifecycle

### 3. Database Operations in UI Thread
**Problem**: SQLite operations in UI update loops
- Database connections not properly managed
- Blocking UI thread with database calls

**Solution**:
- Database connection pooling
- Asynchronous database operations
- Optimized query patterns

### 4. Memory Leaks
**Problem**: Continuous UI updates without cleanup
- Accumulating log entries without size limits
- Unmanaged widget references

**Solution**:
- Limited log entry count
- Proper cleanup of UI components
- Garbage collection optimization

## New Performance Features

### 1. Performance Optimizer (`performance_optimizer.py`)
- Centralized update management
- Configurable update intervals
- Priority-based update scheduling
- Thread-safe operations

### 2. Optimized Tag Manager (`OptimizedTagManager`)
- Cached tag values with minimal locking
- Reduced database access
- Better memory management

### 3. Performance Monitor (`performance_monitor.py`)
- Real-time system metrics
- CPU and memory monitoring
- Performance alerts
- Thread count tracking

### 4. Configuration Management (`performance_config.json`)
- Adjustable update intervals
- Threading parameters
- Caching settings
- Memory management options

## Configuration Options

### UI Update Intervals
```json
{
  "ui_updates": {
    "modbus_status_interval": 5000,
    "mes_status_interval": 3000,
    "alarm_check_interval": 2000,
    "banner_scroll_interval": 200,
    "tag_monitor_interval": 2000,
    "plant_status_interval": 3000,
    "auto_status_interval": 1000
  }
}
```

### Threading Settings
```json
{
  "threading": {
    "max_concurrent_updates": 10,
    "update_worker_sleep": 100,
    "main_thread_sleep": 50
  }
}
```

### Caching Settings
```json
{
  "caching": {
    "tag_cache_interval": 100,
    "max_log_entries": 1000,
    "database_connection_pool_size": 5
  }
}
```

## Performance Monitoring

### Using the Performance Tab
1. Open the "Performance" tab in the application
2. Click "Start Monitoring" to begin tracking system metrics
3. Monitor CPU, memory, and thread usage
4. Check for performance alerts
5. Use "Garbage Collect" button to manually trigger cleanup

### Key Metrics to Watch
- **CPU Usage**: Should stay below 80%
- **Memory Usage**: Should stay below 85%
- **Thread Count**: Should stay below 50
- **Uptime**: Monitor for memory leaks over time

## Troubleshooting Performance Issues

### If Application Still Lags

1. **Check Performance Tab**
   - Look for high CPU or memory usage
   - Check for performance alerts
   - Monitor thread count

2. **Adjust Configuration**
   - Increase update intervals in `performance_config.json`
   - Reduce `max_concurrent_updates`
   - Increase `update_worker_sleep`

3. **Monitor Specific Components**
   - Check Modbus polling frequency
   - Monitor MES client connections
   - Review auto mode operations

4. **System-Level Checks**
   - Ensure adequate system resources
   - Check for other applications consuming resources
   - Monitor disk I/O and network usage

### Common Performance Issues

#### High CPU Usage
- Reduce update frequencies
- Increase worker sleep intervals
- Check for infinite loops in callbacks

#### High Memory Usage
- Reduce log entry limits
- Enable garbage collection
- Check for memory leaks in UI components

#### UI Freezing
- Increase main thread sleep
- Reduce concurrent updates
- Check for blocking operations in UI thread

## Best Practices

### 1. Update Frequency
- Use longer intervals for non-critical updates
- Prioritize important updates (alarms, status)
- Avoid updates faster than 100ms

### 2. Threading
- Keep UI operations in main thread
- Use daemon threads for background tasks
- Properly handle thread cleanup

### 3. Memory Management
- Limit log entry counts
- Clean up unused objects
- Use weak references where appropriate

### 4. Database Operations
- Use connection pooling
- Avoid database calls in UI thread
- Optimize query patterns

## Monitoring and Maintenance

### Regular Checks
1. Monitor performance tab daily
2. Check for memory leaks weekly
3. Review configuration monthly
4. Update performance settings as needed

### Performance Logs
- Performance metrics are logged automatically
- Check logs for patterns and trends
- Use logs to identify bottlenecks

### System Requirements
- Minimum 4GB RAM
- Multi-core CPU recommended
- SSD storage for better I/O performance
- Stable network connection for Modbus/MES

## Emergency Performance Recovery

If the application becomes unresponsive:

1. **Immediate Actions**
   - Close unnecessary tabs
   - Stop auto mode if running
   - Reduce update frequencies

2. **Configuration Reset**
   - Restore default `performance_config.json`
   - Restart the application
   - Monitor performance

3. **System Recovery**
   - Restart the application
   - Check system resources
   - Monitor for recurring issues

## Support and Maintenance

For persistent performance issues:
1. Check the performance monitor logs
2. Review system resource usage
3. Adjust configuration parameters
4. Consider hardware upgrades if needed

## Future Improvements

Planned performance enhancements:
- Advanced caching strategies
- Predictive performance monitoring
- Automatic performance tuning
- Enhanced memory management
- Better thread coordination 