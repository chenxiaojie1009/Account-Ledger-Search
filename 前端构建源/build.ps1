# Taizhang frontend EXE build script (ASCII-only content, run from any folder).
# PowerShell 5.1 reads .ps1 without BOM as ANSI/GBK -> Chinese literals must be avoided.
# csc runs with CWD = build_tmp, all paths passed to csc are ASCII-relative, so no
# encoding issues at all.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 [-FinalName "台账查找前端.exe"] [-Target winexe|exe]
#   -Target winexe (默认) = 无控制台窗口，双击不弹黑框
#   -Target exe            = 保留控制台窗口，便于现场看日志/排错
# Output: <outDir>\TaizhangFrontend.exe, renamed to FinalName when provided.

param([string]$FinalName = '', [string]$Target = 'winexe')

$ErrorActionPreference = 'Stop'

# ---- config ----
# 路径全部相对脚本位置推导，换机器/换目录都能用（仓库根 = 本脚本上一级）
$repoRoot = Split-Path -Parent $PSScriptRoot
$wwwDir = Join-Path $repoRoot 'www'
$outDir = $repoRoot
# ----------------

if (-not (Test-Path -LiteralPath $wwwDir)) { throw "www dir not found: $wwwDir" }
if (-not (Test-Path -LiteralPath $outDir)) { throw "out dir not found: $outDir" }

$srcDir = $PSScriptRoot
$tmpDir = Join-Path $srcDir 'build_tmp'
$outExe = Join-Path $outDir 'TaizhangFrontend.exe'
$cs     = Join-Path $srcDir 'FrontendLauncher.cs'
$csc    = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'

if (-not (Test-Path -LiteralPath $csc))    { throw "csc.exe not found: $csc" }
if (-not (Test-Path -LiteralPath $wwwDir)) { throw "www dir not found: $wwwDir" }
if (-not (Test-Path -LiteralPath $cs))     { throw "source not found: $cs" }
New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null

# 1) re-save source as UTF-8 WITH BOM into build_tmp (csc reads no-BOM as ANSI -> Chinese garbled)
$text = [IO.File]::ReadAllText($cs, [Text.Encoding]::UTF8)
[IO.File]::WriteAllText((Join-Path $tmpDir 'launcher_bom.cs'), $text, (New-Object Text.UTF8Encoding $true))

# 2) collect www files -> response file (fully ASCII)
$lines = New-Object System.Collections.Generic.List[string]
$lines.Add('/nologo')
$lines.Add('/target:' + $Target)
$lines.Add('/optimize+')
$lines.Add('/out:TaizhangFrontend_tmp.exe')

$files = Get-ChildItem -LiteralPath $wwwDir -Recurse -File | Sort-Object FullName
if ($files.Count -eq 0) { throw 'no files in www dir' }
foreach ($f in $files) {
    $rel = $f.FullName.Substring($wwwDir.Length).TrimStart('\', '/')
    $resName = 'www.' + ($rel -replace '\\', '.' -replace '/', '.')
    $lines.Add('/resource:' + $f.FullName + ',' + $resName)
}
$lines.Add('launcher_bom.cs')
[IO.File]::WriteAllLines((Join-Path $tmpDir 'build.rsp'), $lines, [Text.Encoding]::ASCII)

# 3) compile with CWD = build_tmp (relative paths only)
Write-Host ("Compiling with " + $files.Count + " embedded files ...")
Push-Location $tmpDir
try {
    & $csc '@build.rsp'
    if ($LASTEXITCODE -ne 0) { throw 'csc compile failed' }
} finally {
    Pop-Location
}

# 4) move into place
if (Test-Path -LiteralPath $outExe) { Remove-Item -LiteralPath $outExe -Force }
Move-Item -LiteralPath (Join-Path $tmpDir 'TaizhangFrontend_tmp.exe') -Destination $outExe -Force
Remove-Item -LiteralPath (Join-Path $tmpDir 'launcher_bom.cs'), (Join-Path $tmpDir 'build.rsp') -Force -ErrorAction SilentlyContinue

if ($FinalName) {
    $finalPath = Join-Path $outDir $FinalName
    if (Test-Path -LiteralPath $finalPath) { Remove-Item -LiteralPath $finalPath -Force }
    Rename-Item -LiteralPath $outExe -NewName $FinalName
    Write-Host ("Done: " + $finalPath)
} else {
    Write-Host ("Done: " + $outExe)
}
