@echo off
setlocal
cd /d "%~dp0"
if /i not "%CD:~0,2%"=="D:" (
  echo Please extract this project into a writable folder on D: first.
  pause
  exit /b 1
)
set "TEMP=%~dp0work"
set "TMP=%TEMP%"
set "PIP_CACHE_DIR=D:\CodexData\cache\pip"
if not exist "%TEMP%" mkdir "%TEMP%"
py -3.12 -c "import tkinter" >nul 2>&1
if errorlevel 1 (
  echo Install official Python 3.12 for Windows with Tcl/Tk and Python Launcher, then retry.
  pause
  exit /b 1
)
py -3.12 -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --only-binary=:all: numpy==1.26.4 Pillow==11.3.0 opencv-python-headless==4.11.0.86 onnxruntime==1.22.1 yt-dlp
if errorlevel 1 goto failed
set "PATH=%~dp0runtime;%~dp0.venv\Scripts;%PATH%"
where ffmpeg >nul 2>&1
if errorlevel 1 goto ffmpeg_missing
where ffprobe >nul 2>&1
if errorlevel 1 goto ffmpeg_missing
echo Setup complete. Double-click start.cmd.
pause
exit /b 0
:ffmpeg_missing
echo Put ffmpeg.exe and ffprobe.exe in the runtime folder, or add FFmpeg to PATH.
echo See Windows使用说明.md. Python dependencies are installed.
pause
exit /b 1
:failed
echo Setup failed. Read the error above before retrying.
pause
exit /b 1
