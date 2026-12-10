@echo off
rem MAT-EYE launcher. Keep this file ASCII only + CRLF (Korean text breaks cmd parsing).
title MAT-EYE server - closing this window stops it
cd /d "%~dp0"

set "PY="
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY for /f "delims=" %%p in ('where py 2^>nul') do if not defined PY set "PY=%%p"
if not defined PY for /f "delims=" %%p in ('where python 2^>nul ^| findstr /v /i WindowsApps') do if not defined PY set "PY=%%p"
if not defined PY (
  echo [ERROR] Python 3 not found. Please ask IT to install Python 3.10+.
  pause
  exit /b 1
)

echo Python: %PY%
if /i "%~1"=="startup" (
  "%PY%" -X utf8 server.py
) else if /i "%~1"=="share" (
  "%PY%" -X utf8 server.py --open --share
) else (
  "%PY%" -X utf8 server.py --open
)
if errorlevel 3 if not errorlevel 4 exit /b 0
echo.
echo [MAT-EYE stopped] If an error is shown above, send a screenshot of this window.
pause