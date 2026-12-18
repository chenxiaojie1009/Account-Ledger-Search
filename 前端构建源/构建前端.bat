@echo off
chcp 65001 >nul
title 台账查找前端 - 构建
set /p APPVER=<"%~dp0..\VERSION"
echo 正在构建台账查找前端 %APPVER% ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" -FinalName "TaizhangFrontend-%APPVER%.exe"
if errorlevel 1 (
  echo.
  echo 构建失败，请查看上方错误信息。
  pause
  exit /b 1
)
echo.
echo 构建完成：TaizhangFrontend-%APPVER%.exe 已生成。
pause >nul
