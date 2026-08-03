@echo off
cd /d "%~dp0"
start "" http://localhost:4173/index.html
py server.py
if errorlevel 1 python server.py
