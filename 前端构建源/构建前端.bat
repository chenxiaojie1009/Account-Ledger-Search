@echo off
chcp 65001 >nul
title 台账查找前端 - 构建
echo 正在构建台账查找前端 EXE ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" -FinalName "台账查找前端.exe"
if errorlevel 1 (
  echo.
  echo 构建失败，请查看上方错误信息。
  pause
  exit /b 1
)
echo.
echo 构建完成：台账查找前端.exe 已生成。
pause >nul
