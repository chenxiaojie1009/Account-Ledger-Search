param([string]$Name)
$ErrorActionPreference = 'Stop'
$base = Split-Path -Parent $PSScriptRoot
$root = [IO.Path]::GetFullPath((Join-Path $base 'wd-probe'))
$sha = [Security.Cryptography.SHA256]::Create()
$tag = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($root.ToLowerInvariant()))).Replace('-','').Substring(0,24)
if(-not $Name){ $Name = 'Local\TaizhangUpgradeTransaction-' + $tag }
Write-Output $Name
$m = New-Object System.Threading.Mutex($false,$Name)
Write-Output $m.WaitOne(0)
$m.ReleaseMutex()
$m.Dispose()
