@echo off
echo Checking required DLL files...

set "PYTHON32=C:\Program Files (x86)\Python313-32\python.exe"
set "SITE_PACKAGES=C:\Program Files (x86)\Python313-32\Lib\site-packages"

REM Add Python and site-packages to PATH
set "PATH=%PYTHON32%;%SITE_PACKAGES%;%PATH%"
set "PYTHONPATH=%SITE_PACKAGES%"

REM Check for required DLL files
if exist "%SystemRoot%\System32\ADVMOT.dll" (
    echo Found ADVMOT.dll
) else (
    echo Error: ADVMOT.dll not found
    pause
    exit /b 1
)

if exist "%SystemRoot%\System32\PCIE1203.dll" (
    echo Found PCIE1203.dll
) else (
    echo Error: PCIE1203.dll not found
    pause
    exit /b 1
)

echo.
echo Checking AcmP installation...

REM Check if AcmP is already installed
"%PYTHON32%" -c "import AcmP" 2>nul
if %errorlevel% equ 0 (
    echo AcmP is already installed
) else (
    echo AcmP not found, installing from local source...
    echo Installing AcmP from ma-advmot2-main...
    
    REM Install AcmP from local source
    "%PYTHON32%" -m pip install -e ma-advmot2-main
    if %errorlevel% neq 0 (
        echo Error: Failed to install AcmP
        pause
        exit /b 1
    )
)

echo.
echo Starting main application...

REM Debug: Print Python path and environment
echo Python Path:
"%PYTHON32%" -c "import sys; print('\n'.join(sys.path))"

echo.
echo Running application...
"%PYTHON32%" -c "import tkinter; print('Tkinter version:', tkinter.TkVersion)"
"%PYTHON32%" integrated_system.py

if %errorlevel% neq 0 (
    echo Error: Application failed to start
    pause
) 