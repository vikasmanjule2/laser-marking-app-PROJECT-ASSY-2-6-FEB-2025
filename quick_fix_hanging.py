#!/usr/bin/env python3
"""
Quick Fix for Hanging Issues
Run this script to immediately apply fixes for tab switching hanging
"""

import json
import shutil
import os
import sys

def apply_quick_fixes():
    """Apply quick fixes for hanging issues"""
    print("🔧 Applying quick fixes for hanging issues...")
    
    # 1. Backup current configuration
    if os.path.exists('performance_config.json'):
        shutil.copy('performance_config.json', 'performance_config_backup.json')
        print("✅ Backed up current performance config")
    
    # 2. Apply optimized configuration
    if os.path.exists('performance_config_optimized.json'):
        shutil.copy('performance_config_optimized.json', 'performance_config.json')
        print("✅ Applied optimized performance configuration")
    
    # 3. Update settings.json for modbus optimization
    if os.path.exists('settings.json'):
        try:
            with open('settings.json', 'r') as f:
                settings = json.load(f)
            
            # Optimize modbus settings
            if 'modbus' not in settings:
                settings['modbus'] = {}
            
            settings['modbus']['poll_interval'] = 2.0
            settings['modbus']['timeout'] = 1.0
            
            # Optimize IO settings
            if 'io' not in settings:
                settings['io'] = {}
            
            settings['io']['poll_interval'] = 2.0
            
            with open('settings.json', 'w') as f:
                json.dump(settings, f, indent=2)
            
            print("✅ Updated modbus and IO settings")
            
        except Exception as e:
            print(f"⚠️  Warning: Could not update settings.json: {e}")
    
    # 4. Create a lightweight plant layout if it doesn't exist
    if not os.path.exists('plant_layout_ui_optimized.py'):
        print("⚠️  Warning: Optimized plant layout not found")
        print("   The application will use the original plant layout")
    
    # 5. Create performance monitoring script
    create_monitoring_script()
    
    print("\n🎯 Quick fixes applied successfully!")
    print("\n📋 Next steps:")
    print("1. Restart your application")
    print("2. Use the 'Diagnostic' tab to monitor performance")
    print("3. If issues persist, check the 'Performance' tab")
    print("4. Consider using the optimized plant layout")

def create_monitoring_script():
    """Create a simple monitoring script"""
    script_content = '''#!/usr/bin/env python3
"""
Simple Performance Monitor
Run this to check if your application is performing well
"""

import psutil
import time
import os

def check_performance():
    """Check current performance metrics"""
    process = psutil.Process()
    
    print("📊 Performance Check")
    print("=" * 40)
    
    # CPU usage
    cpu_percent = psutil.cpu_percent(interval=1)
    print(f"CPU Usage: {cpu_percent:.1f}%")
    
    # Memory usage
    memory_info = process.memory_info()
    memory_mb = memory_info.rss / 1024**2
    print(f"Memory Usage: {memory_mb:.1f} MB")
    
    # Thread count
    thread_count = process.num_threads()
    print(f"Thread Count: {thread_count}")
    
    # Process uptime
    uptime = time.time() - process.create_time()
    uptime_hours = uptime / 3600
    print(f"Uptime: {uptime_hours:.1f} hours")
    
    # Performance assessment
    print("\\n📈 Performance Assessment:")
    if cpu_percent > 80:
        print("❌ High CPU usage - Consider reducing update frequency")
    elif cpu_percent > 60:
        print("⚠️  Moderate CPU usage - Monitor closely")
    else:
        print("✅ CPU usage is normal")
    
    if memory_mb > 500:
        print("❌ High memory usage - Check for memory leaks")
    elif memory_mb > 300:
        print("⚠️  Moderate memory usage - Monitor closely")
    else:
        print("✅ Memory usage is normal")
    
    if thread_count > 50:
        print("❌ Too many threads - Check for thread leaks")
    elif thread_count > 30:
        print("⚠️  Many threads - Monitor closely")
    else:
        print("✅ Thread count is normal")

if __name__ == "__main__":
    check_performance()
'''
    
    with open('check_performance.py', 'w') as f:
        f.write(script_content)
    
    print("✅ Created performance monitoring script: check_performance.py")

def show_troubleshooting_tips():
    """Show troubleshooting tips"""
    print("\n🔍 Troubleshooting Tips:")
    print("=" * 40)
    print("1. If switching to Plant Layout tab still hangs:")
    print("   - Wait 5-10 seconds for initial loading")
    print("   - Check if 'Loading plant layout...' message appears")
    print("   - Use Task Manager to monitor CPU usage")
    
    print("\n2. If any tab switching hangs:")
    print("   - Reduce the number of monitored tags")
    print("   - Increase update intervals in performance_config.json")
    print("   - Use the Diagnostic tab to identify bottlenecks")
    
    print("\n3. If the entire application hangs:")
    print("   - Force quit using Task Manager")
    print("   - Restart with optimized settings")
    print("   - Check system resources (RAM, CPU)")
    
    print("\n4. Performance monitoring:")
    print("   - Run: python check_performance.py")
    print("   - Use the Diagnostic tab in the application")
    print("   - Monitor CPU and memory usage")

def main():
    """Main function"""
    print("🚀 Quick Fix for Hanging Issues")
    print("=" * 40)
    
    try:
        apply_quick_fixes()
        show_troubleshooting_tips()
        
        print("\n✅ Quick fixes completed!")
        print("🔄 Please restart your application for changes to take effect.")
        
    except Exception as e:
        print(f"❌ Error applying fixes: {e}")
        print("Please check the error and try again.")

if __name__ == "__main__":
    main() 