@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -B -X utf8 -m artdesk %*
) else (
    python -B -X utf8 -m artdesk %*
)
if errorlevel 1 pause
