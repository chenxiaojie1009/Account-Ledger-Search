
# 台账查找 - 后端监控（每 60 秒检查一次，离线时静默启动后端）
# 手动停止：双击 停止监控.bat，或关闭运行本脚本的窗口
$ErrorActionPreference = 'SilentlyContinue'

$base = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe = Join-Path $base 'TaizhangBackend.exe'
$log = Join-Path $base '监控日志.txt'
$pidFile = Join-Path $base '监控进程.pid'
$port = 10600
$tmp = Join-Path $base 'data\tmp'

if (-not (Test-Path $exe)) {
  Write-Host '[错误] 找不到 TaizhangBackend.exe，请把本文件放在 deploy 目录里。'
  exit 1
}

# 单实例：命名互斥量（进程退出自动释放，不会像 pid 文件那样留下过期记录）
$createdNew = $false
$mutex = New-Object System.Threading.Mutex($true, "Local\TaizhangBackendMonitor", [ref]$createdNew)
if (-not $createdNew) {
  Write-Host '监控已经在运行，本次不再重复启动。'
  exit 0
}

New-Item -ItemType Directory -Force -Path $tmp | Out-Null
$env:TEMP = $tmp
$env:TMP = $tmp
$PID | Out-File -FilePath $pidFile -Encoding ascii

function Write-MonitorLog([string]$msg) {
  $line = '[' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '] ' + $msg
  Write-Host $line
  Add-Content -Path $log -Value $line -Encoding UTF8
}

function Test-BackendOnline {
  try {
    $r = Invoke-WebRequest -Uri ('http://127.0.0.1:' + $port + '/') -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop
    return ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500)
  } catch { return $false }
}

Write-MonitorLog '监控已启动（每 60 秒检查一次，离线时后台静默启动）'
$last = $false
while ($true) {
  if (-not (Test-BackendOnline)) {
    Write-MonitorLog '检测到后端离线，正在后台启动...'
    Start-Process -FilePath $exe -WorkingDirectory $base -WindowStyle Hidden
    $ok = $false
    for ($i = 0; $i -lt 60; $i++) {
      Start-Sleep -Seconds 1
      if (Test-BackendOnline) { $ok = $true; break }
    }
    if ($ok) { Write-MonitorLog '后端已恢复在线'; $last = $true }
    else { Write-MonitorLog '启动后 60 秒仍无响应，请双击「诊断.bat」查看原因' }
  } elseif (-not $last) {
    Write-MonitorLog '后端在线，监控中...'
    $last = $true
  }
  Start-Sleep -Seconds 60
}
