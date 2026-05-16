@echo off
title Onion Scraper GUI
python "%~dp0onion_scraper_gui.py"
if errorlevel 1 (
    echo.
    echo  Something went wrong. Make sure you ran install.bat first.
    echo.
    pause
)
