@echo off
setlocal

REM Clean up previous builds
if exist "build" rmdir /s /q build
if exist "dist" rmdir /s /q dist

REM Create spec files
echo Creating spec files...
pyi-makespec --onefile --windowed --name main_app_qt main_app_qt.py
pyi-makespec --onefile --windowed --name table_monitor main_app.py

REM Build both applications
echo Building main_app_qt...
pyinstaller --clean main_app_qt.spec

echo Building table_monitor...
pyinstaller --clean table_monitor.spec

echo Done! Both executables are in the dist folder.
pause
