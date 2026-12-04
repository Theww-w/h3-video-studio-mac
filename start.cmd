@echo off
setlocal
cd /d "%~dp0"
set "TEMP=%~dp0work"
set "TMP=%TEMP%"
if not exist "%TEMP%" mkdir "%TEMP%"
set "PATH=%~dp0runtime;%~dp0.venv\Scripts;%PATH%"
if exist "runtime\python.exe" (
  "runtime\python.exe" -EsB -X utf8 studio.py %*
) else if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -EsB -X utf8 studio.py %*
) else (
  echo Run setup.cmd first. See Windows使用说明.md.
  pause
  exit /b 1
)
if errorlevel 1 pause
