@echo off
setlocal EnableExtensions

rem ============================================================
rem STATCAL ONLINE - TikTok Comment Scraper & MHTML Extractor
rem Robust Windows installer and launcher
rem ============================================================

set "APP_DIR=%~dp0"
set "VENV_DIR=%APP_DIR%.venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "REQUIREMENTS=%APP_DIR%requirements.txt"
set "MAIN_FILE=%APP_DIR%main.py"

pushd "%APP_DIR%" || goto :folder_error

rem The ampersand must be escaped in a Windows batch title.
title STATCAL ONLINE - TikTok Comment Scraper ^& MHTML Extractor

echo ============================================================
echo STATCAL ONLINE - TikTok Comment Scraper and MHTML Extractor
echo ============================================================
echo Application folder:
echo %APP_DIR%
echo.

if not exist "%MAIN_FILE%" (
    echo ERROR: main.py was not found in:
    echo %APP_DIR%
    goto :error
)

if not exist "%REQUIREMENTS%" (
    echo ERROR: requirements.txt was not found in:
    echo %APP_DIR%
    goto :error
)

rem Prefer the Windows Python Launcher because it avoids the
rem Microsoft Store "python.exe" alias when multiple versions exist.
where py >nul 2>nul
if not errorlevel 1 (
    set "PY_CMD=py -3"
    goto :python_found
)

where python >nul 2>nul
if not errorlevel 1 (
    set "PY_CMD=python"
    goto :python_found
)

echo ERROR: Python was not found.
echo Install Python 3.10 or newer and select "Add Python to PATH".
goto :error

:python_found
echo Checking the Python version...
%PY_CMD% -c "import sys; print('Python version:', sys.version.split()[0]); raise SystemExit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
    echo.
    echo ERROR: Python 3.10 or newer is required.
    echo Run "py -0p" in Command Prompt to see installed versions.
    goto :error
)

rem Remove an incomplete environment left by a failed installation.
if exist "%VENV_DIR%" if not exist "%VENV_PY%" (
    echo Removing an incomplete virtual environment...
    rmdir /s /q "%VENV_DIR%"
)

if not exist "%VENV_PY%" (
    echo Creating the Python virtual environment...
    %PY_CMD% -m venv "%VENV_DIR%"
    if errorlevel 1 goto :venv_error
)

if not exist "%VENV_PY%" goto :venv_error

echo Updating pip, setuptools, and wheel...
"%VENV_PY%" -m pip install --upgrade pip setuptools wheel
if errorlevel 1 goto :error

echo Installing required packages...
"%VENV_PY%" -m pip install -r "%REQUIREMENTS%"
if errorlevel 1 goto :error

echo Installing the Chromium browser used by live TikTok extraction...
"%VENV_PY%" -m playwright install chromium
if errorlevel 1 goto :error

echo.
echo Starting STATCAL ONLINE...
"%VENV_PY%" -m streamlit run "%MAIN_FILE%"
set "EXIT_CODE=%ERRORLEVEL%"
popd
exit /b %EXIT_CODE%

:venv_error
echo.
echo ERROR: The virtual environment could not be created correctly.
echo Expected Python executable:
echo %VENV_PY%
echo.
echo Delete the .venv folder, install Python 3.10 or newer,
echo and then run this file again.
goto :error

:folder_error
echo ERROR: The application folder could not be opened.
pause
exit /b 1

:error
echo.
echo Installation or startup failed. Review the message above.
echo.
echo Helpful diagnostic commands:
echo   py -0p
echo   python --version
echo   where python
echo.
popd
pause
exit /b 1
