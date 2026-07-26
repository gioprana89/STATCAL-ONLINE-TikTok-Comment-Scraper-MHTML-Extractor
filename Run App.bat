@echo off
setlocal
cd /d "%~dp0"
title STATCAL ONLINE - TikTok Comment Scraper & MHTML Extractor

if not exist ".venv\Scripts\python.exe" (
  echo The virtual environment has not been installed.
  echo Run "Install and Run.bat" first.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m streamlit run main.py
if errorlevel 1 pause
