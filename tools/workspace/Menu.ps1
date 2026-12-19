#requires -Version 5.1
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$tool=Join-Path $PSScriptRoot 'Get-Projects.ps1'
$catalog=Get-Content -LiteralPath (Join-Path $PSScriptRoot 'projects.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$repos=@($catalog.repositories)
$pub=@($repos | Where-Object visibility -eq 'public')
$prv=@($repos | Where-Object visibility -eq 'private')
Write-Host '项目拉取工具  /  Windows' -ForegroundColor Cyan
Write-Host '默认预览清单。选 2 拉取代码，选 3 更新，选 4 检查。'
Write-Host '工具只管理 Git 源码，不上传、不删除目录，也不安装或运行项目。'
Write-Host ('目标账号  ' + $catalog.owner)
for($k=0;$k -lt $repos.Count;$k++){
    $r=$repos[$k]
    $mark=if ($r.visibility -eq 'public'){'公开'}else{'私有'}
    Write-Host (' {0,2}   {1}   {2}  /  {3}' -f ($k+1),$mark,$r.label,$r.name)
}
Write-Host ''
Write-Host ' 1 预览清单       2 拉取源码       3 安全更新'
Write-Host ' 4 核对当前版本   5 保存版本单     6 按版本单恢复'
Write-Host ' 7 核对版本单     0 退出'
$action=(Read-Host '选择操作，回车预览').Trim()
if (!$action){ $action='1' }
if ($action -eq '0'){exit 0}
$op=@{'1'='Plan';'2'='Clone';'3'='Sync';'4'='Verify';'5'='Freeze';'6'='Restore';'7'='Verify'}
if (!$op.ContainsKey($action)){throw '请输入 0 到 7 之间的数字'}
if ($action -eq '1'){ & $tool -Action Plan -Scope All; exit $LASTEXITCODE }
$opts=@{Action=$op[$action]}
Write-Host ('输入项目编号可单独处理，P 选择全部 ' + $pub.Count + ' 个公开项目。')
if ($prv.Count -gt 0){ Write-Host ('S 选择 ' + $prv.Count + ' 个私有项目，A 选择全部 ' + $repos.Count + ' 个项目。需要相应账号权限。') }
$choice=(Read-Host '选择范围，回车默认 P').Trim()
if (!$choice -or $choice -eq 'P'){$opts.Scope='Public'}
elseif ($choice -eq 'S' -and $prv.Count -gt 0){$opts.Scope='Private'}
elseif ($choice -eq 'A' -and $prv.Count -gt 0){$opts.Scope='All'}
elseif ($choice -match '^[1-9][0-9]?$' -and [int]$choice -le $repos.Count){ $opts.Project=$repos[([int]$choice - 1)].name }
else {throw '无效范围，已退出'}
$dir=(Read-Host '输入存放项目的文件夹完整路径，例如 D:\Projects，留空退出').Trim().Trim('"')
if (!$dir){exit 0}
if (-not [IO.Path]::IsPathRooted($dir) -or $dir -match '^[A-Za-z]:[^\\/]'){throw '请提供完整文件夹路径'}
$opts.Destination=$dir
if ($action -in @('5','6','7')){
    $msg=if($action -eq '5'){'填写新版本单的完整路径，文件不能已存在'}else{'填写现有版本单的完整路径'}
    $filename=(Read-Host ($msg+'，例如 D:\versions.json')).Trim().Trim('"')
    if (!$filename){exit 0}
    if (-not [IO.Path]::IsPathRooted($filename) -or $filename -notmatch '\.json$'){throw '请提供完整的 JSON 文件路径'}
    $opts.LockFile=$filename
}
& $tool @opts
exit $LASTEXITCODE
