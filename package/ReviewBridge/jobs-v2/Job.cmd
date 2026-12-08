@echo off
setlocal
"%~dp0..\..\NPU-Bench\2026-12-08-portable\venv\Scripts\python.exe" -I -B "%~dp0job.py" %*
exit /b %errorlevel%
