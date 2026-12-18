@echo off
chcp 65001 >nul
echo 自动看门狗已停用，不再在后台检查或重启后端。
echo 已运行监控请手动关闭对应进程；请使用人工升级而不是监控重启进行更新。
pause
exit /b 0
