@echo off
cd /d "%~dp0"
title Amber
.venv\Scripts\python -m app open
if errorlevel 1 pause
