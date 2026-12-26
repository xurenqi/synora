@echo off
cd /d "%~dp0"
"%~dp0runtime\python.exe" -X utf8 "%~dp0link_startup.py" stop
if errorlevel 1 pause

