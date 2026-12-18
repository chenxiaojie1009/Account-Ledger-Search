# 受管后端首次安装：由操作员先关闭旧后端与旧监控；不终止进程，不改动 data 或数据库。
param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$packageRoot = Split-Path -Parent $PSScriptRoot
$installRoot = if($env:TZ_UPGRADE_INSTALL_ROOT){[IO.Path]::GetFullPath($env:TZ_UPGRADE_INSTALL_ROOT)}else{Split-Path -Parent $packageRoot}
$manifestFile = Join-Path $PSScriptRoot 'payload.json'
if(-not (Test-Path -LiteralPath $manifestFile -PathType Leaf)){throw '更新包缺少 payload.json'}
$manifest = Get-Content -LiteralPath $manifestFile -Raw -Encoding UTF8 | ConvertFrom-Json
function Get-Sha256([string]$file){
  $stream=[IO.File]::OpenRead($file)
  try{$sha=[Security.Cryptography.SHA256]::Create();try{[BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','').ToLowerInvariant()}finally{$sha.Dispose()}}finally{$stream.Dispose()}
}
if($manifest.product -ne 'TaizhangManagedBackend' -or $manifest.format -ne 1){throw '不支持的更新包格式'}
$docs=@($manifest.releaseFiles)
if($docs.Count -lt 2){throw '更新包缺少启动器或后端文件清单'}
foreach($doc in $docs){
  if([IO.Path]::IsPathRooted($doc.name) -or $doc.name -match '[/\\]|\.\.'){throw '文件清单含非法路径'}
  $source=Join-Path $PSScriptRoot ('payload\'+$doc.name)
  if(-not (Test-Path -LiteralPath $source -PathType Leaf)){throw ('缺少文件：'+$doc.name)}
  if((Get-Sha256 $source) -ne $doc.sha256){throw ('文件校验不符：'+$doc.name)}
}
foreach($doc in $docs){Write-Output ('校验通过：'+$doc.name)}
if($CheckOnly){Write-Output '仅校验，未替换文件。';exit 0}
if(Test-Path -LiteralPath (Join-Path $installRoot 'data\updates\state.json')){throw '有旧的受管状态。不可直接覆盖；停止服务后按恢复记录处理。'}
if(-not (Test-Path -LiteralPath (Join-Path $installRoot 'data') -PathType Container)){throw '缺少现有 data 目录。必须先恢复备份或复制正确部署目录，不能初始化空白部署。'}
# 不可确认“没有旧的直接启动进程”，因此默认只允许部署原件未被其他进程占用；若占用则停止而不会强杀。
$locks = @()
try {
  foreach($doc in $docs){
    $target=Join-Path $installRoot $doc.name
    $tmp=Join-Path $installRoot ($doc.name+'.install-'+[Guid]::NewGuid().ToString('N')+'.new')
    try{
      Copy-Item -LiteralPath (Join-Path $PSScriptRoot ('payload\'+$doc.name)) -Destination $tmp -ErrorAction Stop
      # 旧文件被占用时 Windows 将拒绝替换；此时保留旧文件和备选文件，不做破坏性处理。
      if(Test-Path -LiteralPath $target){Copy-Item -LiteralPath $target -Destination (Join-Path $PSScriptRoot ('backup-'+$doc.name)) -Force}
      Move-Item -LiteralPath $target -Destination (Join-Path $PSScriptRoot ('taken-'+$doc.name)) -Force -ErrorAction SilentlyContinue
      if(Test-Path -LiteralPath $target){throw ('旧文件仍可运行或无法替换：'+$doc.name+'。请先停止旧后端和旧监控。')}
      Move-Item -LiteralPath $tmp -Destination $target -Force -ErrorAction Stop
    }catch{throw $_.Exception.Message}finally{if(Test-Path -LiteralPath $tmp){Remove-Item -LiteralPath $tmp -Force}}
  }
  Write-Output '程序文件已校验安装。data 未移动。请双击 update-launcher.exe，不要继续运行旧监控。'
} finally {}
