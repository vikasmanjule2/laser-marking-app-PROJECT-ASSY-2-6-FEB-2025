# Hanging Issues Troubleshooting Guide

## 🚨 Immediate Solutions for Hanging Issues

### 1. **Use Optimized Configuration**
Replace your current `performance_config.json` with the optimized version:

```bash
# Backup current config
cp performance_config.json performance_config_backup.json

# Use optimized config
cp performance_config_optimized.json performance_config.json
```

### 2. **Increase Modbus Poll Interval**
Edit `settings.json` and increase the modbus poll interval:

```json
{
  "modbus": {
    "poll_interval": 2.0
  }
}
```

### 3. **Reduce UI Update Frequency**
The optimized configuration reduces update frequencies:
- Modbus status: 10 seconds (was 5 seconds)
- MES status: 5 seconds (was 3 seconds)
- Alarm checks: 5 seconds (was 2 seconds)
- Tag monitor: 5 seconds (was 2 seconds)

## 🔍 Performance Diagnostic Tools

### **Diagnostic Tab**
1. Open the "Diagnostic" tab in your application
2. Click "Start Diagnostic" to monitor performance
3. Watch for:
   - CPU usage > 80%
   - Memory usage > 85%
   - Thread count > 50
   - Memory leaks

### **Performance Tab**
1. Open the "Performance" tab
2. Monitor real-time metrics
3. Check for performance alerts

## 🛠️ Manual Performance Optimizations

### **1. Reduce Modbus Polling**
```python
# In settings.json
{
  "modbus": {
    "poll_interval": 3.0,  # Increase from 1.0
    "timeout": 1.0         # Reduce from 2.0
  }
}
```

### **2. Optimize UI Updates**
```python
# In performance_config.json
{
  "ui_updates": {
    "modbus_status_interval": 15000,  # 15 seconds
    "mes_status_interval": 10000,     # 10 seconds
    "alarm_check_interval": 10000,    # 10 seconds
    "tag_monitor_interval": 10000     # 10 seconds
  }
}
```

### **3. Memory Management**
```python
# In performance_config.json
{
  "memory_management": {
    "enable_garbage_collection": true,
    "gc_interval_seconds": 120,       # 2 minutes
    "max_treeview_items": 300         # Reduce from 1000
  }
}
```

## 🔧 Advanced Troubleshooting

### **1. Check for Memory Leaks**
```python
# Run this in Python console
import gc
import psutil
import os

process = psutil.Process(os.getpid())
print(f"Memory: {process.memory_info().rss / 1024**2:.1f} MB")
print(f"Threads: {process.num_threads()}")

# Force garbage collection
collected = gc.collect()
print(f"Collected: {collected} objects")
```

### **2. Monitor Thread Count**
```python
# Check for thread leaks
import threading
print(f"Active threads: {threading.active_count()}")
```

### **3. Profile CPU Usage**
```python
# Monitor CPU usage
import psutil
cpu_percent = psutil.cpu_percent(interval=1)
print(f"CPU Usage: {cpu_percent}%")
```

## 🚀 Performance Optimization Scripts

### **Quick Performance Fix**
```bash
# Run this script to apply optimizations
python -c "
import json
import shutil

# Backup current config
shutil.copy('performance_config.json', 'performance_config_backup.json')

# Apply optimized config
shutil.copy('performance_config_optimized.json', 'performance_config.json')

print('Performance optimizations applied!')
print('Restart your application for changes to take effect.')
"
```

### **Monitor Performance**
```bash
# Run performance monitoring
python performance_diagnostic.py
```

## 🔍 Common Causes of Hanging

### **1. Excessive Modbus Polling**
- **Symptom**: High CPU usage, slow UI response
- **Solution**: Increase poll interval, reduce timeout

### **2. Memory Leaks**
- **Symptom**: Gradually increasing memory usage
- **Solution**: Enable garbage collection, reduce log entries

### **3. Thread Contention**
- **Symptom**: High thread count, UI freezing
- **Solution**: Reduce concurrent updates, optimize threading

### **4. Database Connection Issues**
- **Symptom**: Slow database operations, connection timeouts
- **Solution**: Reduce connection pool size, optimize queries

### **5. UI Update Overload**
- **Symptom**: UI lag, unresponsive interface
- **Solution**: Reduce update frequency, batch updates

## 📊 Performance Monitoring

### **Real-time Monitoring**
1. Use the "Diagnostic" tab for real-time monitoring
2. Watch CPU, memory, and thread metrics
3. Check for performance alerts

### **Log Analysis**
```bash
# Check application logs for errors
grep -i "error\|timeout\|hang" *.log
```

### **System Resources**
```bash
# Monitor system resources
tasklist /FI "IMAGENAME eq python.exe"
```

## 🛡️ Prevention Strategies

### **1. Regular Maintenance**
- Restart application daily
- Monitor performance metrics
- Clean up log files

### **2. Resource Management**
- Limit concurrent operations
- Use connection pooling
- Implement proper error handling

### **3. Configuration Management**
- Use optimized configurations
- Regular performance testing
- Monitor for configuration drift

## 🆘 Emergency Recovery

### **If Application Hangs:**
1. **Force Quit**: Use Task Manager to end the process
2. **Check Logs**: Review error logs for root cause
3. **Apply Optimizations**: Use optimized configuration
4. **Restart**: Restart with optimized settings

### **If System Becomes Unresponsive:**
1. **Save Work**: Save any unsaved work
2. **Restart Application**: Close and restart
3. **Check Resources**: Monitor CPU and memory
4. **Apply Fixes**: Use diagnostic tools to identify issues

## 📞 Support Information

### **Performance Issues Checklist:**
- [ ] CPU usage < 80%
- [ ] Memory usage < 85%
- [ ] Thread count < 50
- [ ] No memory leaks
- [ ] Optimized configuration applied
- [ ] Modbus polling interval increased
- [ ] UI update frequency reduced

### **Contact Information:**
- Use the Diagnostic tab for real-time monitoring
- Check performance logs for detailed analysis
- Apply optimizations from this guide

## 🎯 Quick Fix Summary

1. **Replace** `performance_config.json` with optimized version
2. **Increase** modbus poll interval to 2.0 seconds
3. **Monitor** performance using Diagnostic tab
4. **Restart** application after applying changes
5. **Watch** for performance alerts and issues

This should resolve most hanging and performance issues in your Laser Marking application. 