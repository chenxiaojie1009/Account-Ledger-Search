@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PORT=10600"

rem 临时目录放到 deploy\data\tmp，避免系统 TEMP 被安全软件限制导致后端起不来
if not exist "%~dp0data\tmp" mkdir "%~dp0data\tmp" >nul 2>nul
set "TEMP=%~dp0data\tmp"
set "TMP=%~dp0data\tmp"

echo ============================================
echo   台账查找 - 启动后端（端口 %PORT%）
echo ============================================
echo.

if exist "TaizhangBackend.exe" (
  echo [1/3] 启动 TaizhangBackend.exe ...
  start "台账后端" "%~dp0TaizhangBackend.exe"
  set "OPEN_URL=http://127.0.0.1:%PORT%/admin"
) else (
  where node >nul 2>nul
  if errorlevel 1 (
    echo [错误] deploy 目录里没有 TaizhangBackend.exe，也没有找到 Node.js。
    echo        请先在 backend 目录双击 build_backend.bat 生成 EXE，
    echo        或安装 Node.js 后重试。
    pause
    exit /b 1
  )
  echo [1/3] 未找到 TaizhangBackend.exe，改用 Node 版后端 ...
  echo        Node 版只提供数据接口，没有后台管理网页。
  start "台账后端" /d "%~dp0.." cmd /c "node server.js"
  set "OPEN_URL=http://127.0.0.1:%PORT%/"
)

echo [2/3] 等待后端就绪（最多 30 秒）...
set "READY="
for /l %%i in (1,1,30) do (
  if not defined READY (
    powershell -NoProfile -Command "try{ $c=New-Object Net.Sockets.TcpClient; $c.Connect('127.0.0.1',%PORT%); $c.Close(); exit 0 }catch{ exit 1 }" >nul 2>nul
    if not errorlevel 1 set "READY=1"
    if not defined READY timeout /t 1 >nul
  )
)

if not defined READY (
  echo.
  echo [失败] 后端没有在 %PORT% 端口启动起来。
  echo   常见原因：
  echo     - 10600 端口被别的程序占用
  echo     - 安全软件 / 防火墙拦住了后端程序
  echo     - deploy 目录不可写（数据要写到 data 目录）
  echo   查看日志：
  echo     %~dp0data\backend-start.log  ^(TaizhangBackend.exe 版^)
  echo     %~dp0..\data\backend-node.log  ^(Node 版^)
  pause
  exit /b 1
)

echo [3/3] 打开 %OPEN_URL%
start "" "%OPEN_URL%"
exit /b 0