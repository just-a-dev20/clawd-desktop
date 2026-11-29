@echo off
rem Launch Clawd on Windows (creates a local venv on first run).
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  py -3 -m venv .venv || python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
)
start "" ".venv\Scripts\pythonw.exe" -m clawd_pet %*
