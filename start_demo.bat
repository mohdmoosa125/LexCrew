@echo off
rem Starts the LexCrew demo and opens it in the browser. Keep this window open during the demo.
title LexCrew demo - keep this window open
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
set PYTHONUTF8=1
"C:\RAG System\.venv\Scripts\python.exe" webapp.py %*
echo.
echo The demo has stopped. If you did not stop it, copy the messages above.
pause
