@echo off
title FicSave
echo Starting FicSave...
echo.

REM Check Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python was not found on your computer.
    echo.
    echo Please install Python 3.10 or newer from:
    echo   https://www.python.org/downloads/
    echo.
    echo IMPORTANT: During installation, check the box that says
    echo "Add Python to PATH" before clicking Install Now.
    echo.
    pause
    exit /b 1
)

REM Create virtual environment if it doesn't exist yet
if not exist venv\Scripts\activate.bat (
    echo First run -- setting up. This takes a minute...
    echo.
    python -m venv venv
    if errorlevel 1 (
        echo ERROR: Could not create a virtual environment.
        echo Make sure Python installed correctly and try again.
        pause
        exit /b 1
    )
)

REM Activate and install/update dependencies
call venv\Scripts\activate
pip install -r requirements.txt -q --disable-pip-version-check
if errorlevel 1 (
    echo.
    echo ERROR: Could not install dependencies.
    echo Check your internet connection and try again.
    pause
    exit /b 1
)

echo.
python run.py
pause
