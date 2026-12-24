@echo off
title Phonidget
call "%~dp0pc\prepare.cmd"
if not errorlevel 1 "%~dp0pc\.venv\Scripts\python.exe" "%~dp0pc\main.py"
pause
