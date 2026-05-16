@echo off
title Onion Scraper — Dependency Installer
color 0A

echo.
echo  ============================================
echo   Onion Scraper — Installing Dependencies
echo  ============================================
echo.

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo  [ERROR] Python not found!
    echo.
    echo  Please install Python 3.9+ from:
    echo  https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

echo  Python found:
python --version
echo.

:: Install packages
echo  Installing required packages ...
echo.

pip install "requests[socks]" beautifulsoup4 rich lxml PySocks --break-system-packages 2>nul || ^
pip install "requests[socks]" beautifulsoup4 rich lxml PySocks

if errorlevel 1 (
    echo.
    echo  [ERROR] Installation failed.
    echo  Try running this as Administrator, or run:
    echo  pip install requests[socks] beautifulsoup4 rich lxml PySocks
    echo.
    pause
    exit /b 1
)

echo.
echo  ============================================
echo   All dependencies installed successfully!
echo  ============================================
echo.
echo  To start the scraper, run:  run.bat
echo.
pause
