@echo off
cd /d "%~dp0"
if defined SYNORA_LINK_PYTHON (
  "%SYNORA_LINK_PYTHON%" -X utf8 link_auth.py --login
) else (
  "%~dp0..\Synora-Link-integration\.venv\Scripts\python.exe" -X utf8 link_auth.py --login
)
if errorlevel 1 pause

