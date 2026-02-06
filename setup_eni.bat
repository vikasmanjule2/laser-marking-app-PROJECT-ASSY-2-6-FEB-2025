@echo off
setlocal enabledelayedexpansion

:: Check if running as administrator
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo Please run this script as Administrator
    pause
    exit /b 1
)

:: Set paths
set "ENI_SOURCE=%~dp0config.eni"
set "ENI_DEST1=C:\Program Files\Advantech\Motion\ENI\config.eni"
set "ENI_DEST2=C:\Program Files (x86)\Advantech\Motion\ENI\config.eni"

:: Create directories if they don't exist
if not exist "C:\Program Files\Advantech\Motion\ENI" (
    mkdir "C:\Program Files\Advantech\Motion\ENI"
)
if not exist "C:\Program Files (x86)\Advantech\Motion\ENI" (
    mkdir "C:\Program Files (x86)\Advantech\Motion\ENI"
)

:: Copy ENI file to both locations
echo Copying ENI file...
copy /Y "%ENI_SOURCE%" "%ENI_DEST1%" >nul
if %errorLevel% neq 0 (
    echo Failed to copy ENI file to %ENI_DEST1%
    pause
    exit /b 1
)

copy /Y "%ENI_SOURCE%" "%ENI_DEST2%" >nul
if %errorLevel% neq 0 (
    echo Failed to copy ENI file to %ENI_DEST2%
    pause
    exit /b 1
)

:: Verify ENI files
echo Verifying ENI files...
if not exist "%ENI_DEST1%" (
    echo ENI file not found at %ENI_DEST1%
    pause
    exit /b 1
)

if not exist "%ENI_DEST2%" (
    echo ENI file not found at %ENI_DEST2%
    pause
    exit /b 1
)

echo ENI file setup completed successfully!
echo.
echo The ENI file has been installed to:
echo %ENI_DEST1%
echo %ENI_DEST2%
echo.
echo You can now run the system using run_system.bat
pause 