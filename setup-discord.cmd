@echo off
title Phonidget Discord setup
call "%~dp0pc\prepare.cmd"
if not errorlevel 1 "%~dp0pc\.venv\Scripts\python.exe" "%~dp0pc\discord_setup.py"
pause
