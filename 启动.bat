@echo off
cd /d "%~dp0"

echo.
echo   ============================================
echo     Mini Warehouse Simulator
echo   ============================================
echo.

where python >nul 2>&1
if %errorlevel% neq 0 (
    echo   [ERROR] Python not found in PATH
    echo   Please install Python first:
    echo   https://www.python.org/downloads/
    echo.
    pause
    exit /b
)

echo   Starting server...
start /B python server.py
timeout /t 3 /nobreak >nul
echo   Opening browser...
start http://localhost:8080
echo.
echo   Server: http://localhost:8080
echo   Close this window to stop.
echo.
pause
