@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 台账后端监控（关闭此窗口即停止监控）
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0监控后端.ps1"
echo.
echo 监控已退出。
pause >nul
