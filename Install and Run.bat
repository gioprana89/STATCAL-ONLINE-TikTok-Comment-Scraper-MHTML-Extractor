@echo off
setlocal
cd /d "%~dp0"
title STATCAL ONLINE - TikTok Comment Scraper & MHTML Extractor

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.10 or newer and enable "Add Python to PATH".
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating the Python virtual environment...
  python -m venv .venv
  if errorlevel 1 goto :error
)

echo Updating pip...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :error

echo Installing required packages...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :error

echo Installing the Chromium browser used by live TikTok extraction...
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto :error

echo Starting STATCAL ONLINE...
".venv\Scripts\python.exe" -m streamlit run main.py
exit /b 0

:error
echo.
echo Installation or startup failed. Review the message above.
pause
exit /b 1
