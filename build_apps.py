import os
import sys
import subprocess
import shutil
from pathlib import Path

def clean_build_artifacts():
    """Remove build artifacts from previous builds."""
    build_dirs = ['build', 'dist', '__pycache__']
    for item in build_dirs:
        if os.path.exists(item):
            if os.path.isdir(item):
                shutil.rmtree(item)
            else:
                os.remove(item)

def build_app(script_name, app_name):
    """Build a single application using PyInstaller."""
    print(f"\nBuilding {app_name}...")
    
    # Common PyInstaller options
    pyinstaller_args = [
        '--name', app_name,
        '--onefile',
        '--windowed',
        '--noconsole',  # This hides the console window
        '--distpath', 'dist',
        '--workpath', 'build',
        '--specpath', 'build',
        script_name
    ]
    
    # Add additional data files if needed
    data_files = ['settings.json', 'config.json']  # Add other required files here
    for file in data_files:
        file_path = os.path.abspath(file)
        if os.path.exists(file_path):
            pyinstaller_args.extend(['--add-data', f'{file_path};.'])
    
    # Run PyInstaller using the current Python interpreter
    try:
        subprocess.run(
            [sys.executable, '-m', 'PyInstaller'] + pyinstaller_args,
            check=True
        )
        print(f"✓ {app_name} built successfully!")
        return True
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to build {app_name}: {e}")
        return False

def install_requirements():
    """Install required Python packages."""
    print("\nInstalling required packages...")
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--user", "pyinstaller", "psutil", "pywin32"],
            check=True
        )
        return True
    except subprocess.CalledProcessError as e:
        print(f"✗ Failed to install requirements: {e}")
        return False

def main():
    # Clean previous builds
    print("Cleaning previous build artifacts...")
    clean_build_artifacts()
    
    # Create dist directory if it doesn't exist
    os.makedirs('dist', exist_ok=True)
    
    # Install required packages
    if not install_requirements():
        print("Failed to install required packages. Exiting...")
        return
    
    # Build applications
    success = True
    apps = [
        ('main_app_qt.py', 'MainApp'),
        ('Data_monitor.py', 'DataMonitor')
    ]
    
    for script, name in apps:
        if not build_app(script, name):
            success = False
            print(f"Failed to build {name}, continuing with next application...")
    
    if success:
        print("\n✓ Build process completed successfully!")
        print(f"Executables are available in: {os.path.abspath('dist')}")
    else:
        print("\n✗ Build process completed with errors. Please check the output above.")
        sys.exit(1)

if __name__ == "__main__":
    main()
