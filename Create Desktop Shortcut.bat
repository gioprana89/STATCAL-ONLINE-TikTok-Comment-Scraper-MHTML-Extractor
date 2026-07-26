@echo off
setlocal
cd /d "%~dp0"
set "APPDIR=%CD%"
set "SHORTCUT=%USERPROFILE%\Desktop\STATCAL ONLINE - TikTok Comment Extractor.lnk"

powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%SHORTCUT%'); $s.TargetPath = '%APPDIR%\Run App.bat'; $s.WorkingDirectory = '%APPDIR%'; if (Test-Path '%APPDIR%\app_icon.ico') { $s.IconLocation = '%APPDIR%\app_icon.ico' }; $s.Description = 'STATCAL ONLINE - TikTok Comment Scraper and MHTML Extractor'; $s.Save()"

if exist "%SHORTCUT%" (
  echo Desktop shortcut created successfully.
) else (
  echo The desktop shortcut could not be created.
)
pause
