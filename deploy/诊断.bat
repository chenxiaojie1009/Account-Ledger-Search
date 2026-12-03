@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ===== 台账查找 后端诊断 =====
echo 时间: %date% %time%
echo 目录: %~dp0
echo.
echo [文件检查]
if exist TaizhangBackend.exe (echo   TaizhangBackend.exe : 有) else (echo   TaizhangBackend.exe : 没有)
if exist ..\server.js (echo   ..\server.js : 有) else (echo   ..\server.js : 没有)
if exist data\app.db (echo   data\app.db : 有) else (echo   data\app.db : 没有)
echo.
echo [Node]
where node 2>nul && node -v
echo.
echo [Python]
where python 2>nul && python --version
echo.
echo [10600 端口监听情况]
netstat -ano | findstr :10600
echo.
echo [HTTP 检查 http://127.0.0.1:10600/]
powershell -NoProfile -Command "try{ $r=Invoke-WebRequest -Uri 'http://127.0.0.1:10600/' -UseBasicParsing -TimeoutSec 5; 'HTTP ' + $r.StatusCode }catch{ '连接失败: ' + $_.Exception.Message }"
echo.
echo [日志]
if exist data\backend-start.log (
  echo --- data\backend-start.log ---
  type data\backend-start.log
)
if exist ..\data\backend-node.log (
  echo --- ..\data\backend-node.log ---
  type ..\data\backend-node.log
)
echo.
pause
