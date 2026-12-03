@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "监控进程.pid" (
  echo 没有找到运行中的监控（监控进程.pid 不存在）。
  "%SystemRoot%\System32\ping.exe" -n 3 127.0.0.1 >nul
  exit /b 0
)
set /p MPID=<监控进程.pid
taskkill /F /PID %MPID% >nul 2>nul
if errorlevel 1 echo 监控进程已不存在（可能已退出）。
if not errorlevel 1 echo 监控已停止（后端保持运行）。
del /q "监控进程.pid" >nul 2>nul
"%SystemRoot%\System32\ping.exe" -n 3 127.0.0.1 >nul
