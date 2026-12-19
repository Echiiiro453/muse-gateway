@echo off
rem muse-gateway launcher for Task Scheduler / Windows startup.
rem Explicit override, local .venv, then the older parent .venv.
rem Logs go to %LOCALAPPDATA%\muse-gateway\gateway.log.
setlocal EnableExtensions DisableDelayedExpansion
set "PYTHONIOENCODING=utf-8"
if not defined PORT set "PORT=18081"
rem resolve the interpreter relative to THIS script before changing dir
rem local .venv only counts when complete (python.exe + pyvenv.cfg)
if not defined MUSE_GW_PYTHON if exist "%~dp0..\.venv\Scripts\python.exe" if exist "%~dp0..\.venv\pyvenv.cfg" set "MUSE_GW_PYTHON=%~dp0..\.venv\Scripts\python.exe"
if not defined MUSE_GW_PYTHON set "MUSE_GW_PYTHON=%~dp0..\..\.venv\Scripts\python.exe"
cd /d "%~dp0.." || exit /b 1

if not exist "%MUSE_GW_PYTHON%" (
  echo [start_gateway] interpreter not found. Open Muse.cmd to install. 1>&2
  exit /b 1
)

set "LOGDIR=%LOCALAPPDATA%\muse-gateway"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
set "LOGFILE=%LOGDIR%\gateway.log"
if exist "%LOGFILE%" for %%F in ("%LOGFILE%") do if %%~zF GTR 10485760 move /y "%LOGFILE%" "%LOGFILE%.old" >nul

echo. >> "%LOGFILE%"
echo [start_gateway] starting %date% %time% >> "%LOGFILE%"
"%MUSE_GW_PYTHON%" server.py --port %PORT% >> "%LOGFILE%" 2>&1
