#requires -Version 5.1
<#
  Run from Windows PowerShell 5.1 or PowerShell 7.
  No arguments = offline plan. No push, no force reset, no local deletion.
#>
[CmdletBinding()]
param(
    [ValidateSet('Plan','Clone','Sync','Verify','Freeze','Restore')]
    [string]$Action = 'Plan',
    [ValidateSet('Public','Private','All')]
    [string]$Scope = 'Public',
    [string]$Project = '',
    [string]$Destination = (Join-Path (Get-Location).Path 'Projects'),
    [string]$LockFile = ''
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (Get-Variable PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue) {
    $PSNativeCommandUseErrorActionPreference = $false
}
if ($env:GIT_DIR -or $env:GIT_WORK_TREE -or $env:GIT_INDEX_FILE) {
    throw '当前会话覆盖了 Git 目录位置。请在普通 PowerShell 窗口中重试。'
}
function Invoke-ProjectGit {
    param([string[]]$Arguments, [string]$Hint = 'Git 操作未成功')
    $previous = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $out = @(& git @Arguments 2>$null)
        $code = $LASTEXITCODE
    } finally { $ErrorActionPreference = $previous }
    if ($code -ne 0) { throw ("{0}（Git {1}）" -f $Hint, $code) }
    return $out
}
function Get-HeadId([string]$Dir) {
    $id = [string](Invoke-ProjectGit -Arguments @('-C',$Dir,'rev-parse','--verify','HEAD') -Hint '无法读取本地提交')
    if ($id -notmatch '^[0-9a-f]{40}$') { throw '提交编号格式异常' }
    return $id
}
function Assert-OrdinaryFolder([string]$Path) {
    $entry = Get-Item -Force -LiteralPath $Path
    if (-not $entry.PSIsContainer -or ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw '目标是文件或目录链接，为防止写错位置已跳过'
    }
}
function Assert-Checkout([string]$Dir,[string]$Origin) {
    Assert-OrdinaryFolder $Dir
    if (-not (Test-Path -LiteralPath (Join-Path $Dir '.git') -PathType Container)) {
        throw '同名目录已存在，且不是本工具可管理的独立 Git 副本'
    }
    Assert-OrdinaryFolder (Join-Path $Dir '.git')
    $inside = [string](Invoke-ProjectGit -Arguments @('-C',$Dir,'rev-parse','--is-inside-work-tree'))
    if ($inside -ne 'true') { throw '此目录不是可用的 Git 工作区' }
    $origins = @(Invoke-ProjectGit -Arguments @('-C',$Dir,'config','--local','--get-all','remote.origin.url') -Hint '仓库缺少 origin')
    if ($origins.Count -ne 1 -or $origins[0].TrimEnd('/') -ine $Origin) {
        throw '本地 origin 与目录清单不一致，未改动'
    }
    $dirty = @(Invoke-ProjectGit -Arguments @('--no-optional-locks','-C',$Dir,'status','--porcelain=v1','--untracked-files=normal') -Hint '无法检查本地改动')
    if ($dirty.Count -gt 0) { throw '有本地修改或未跟踪文件，先自行保存，本次跳过' }
    foreach ($flag in @('MERGE_HEAD','rebase-merge','rebase-apply','CHERRY_PICK_HEAD','REVERT_HEAD','BISECT_START','sequencer')) {
        if (Test-Path -LiteralPath (Join-Path (Join-Path $Dir '.git') $flag)) { throw '存在未结束的 Git 操作，跳过' }
    }
}
function Assert-ReadableSource([string]$Dir) {
    $null = Invoke-ProjectGit -Arguments @('-C',$Dir,'cat-file','-e','HEAD:README.md') -Hint '提交缺少 README.md'
    if (-not (Test-Path -LiteralPath (Join-Path $Dir 'README.md') -PathType Leaf)) { throw '工作区没有 README.md' }
    $null = Invoke-ProjectGit -Arguments @('-C',$Dir,'fsck','--connectivity-only','--no-dangling') -Hint 'Git 对象链不完整'
    if (Test-Path -LiteralPath (Join-Path $Dir '.gitmodules')) {
        $mods = @(Invoke-ProjectGit -Arguments @('-C',$Dir,'submodule','status','--recursive') -Hint '子模块状态不可读')
        if (@($mods | Where-Object {$_ -match '^[+U-]'}).Count -gt 0) { throw '子模块未就绪，请先核实来源和版本' }
    }
    $attributes = @(Invoke-ProjectGit -Arguments @('-C',$Dir,'ls-files','--','.gitattributes','*/.gitattributes'))
    $tracksLfs = $false
    foreach ($file in $attributes) {
        if ((Test-Path -LiteralPath (Join-Path $Dir $file) -PathType Leaf) -and (Select-String -LiteralPath (Join-Path $Dir $file) -Pattern 'filter=lfs' -Quiet)) { $tracksLfs = $true; break }
    }
    if ($tracksLfs) {
        $files = @(Invoke-ProjectGit -Arguments @('-C',$Dir,'lfs','ls-files') -Hint '需要安装 Git LFS 并拉取大文件')
        if (@($files | Where-Object {$_ -match '^\w+ - '}).Count -gt 0) { throw '存在未取回的 Git LFS 文件' }
    }
}
$catalog = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'projects.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$owner = [string]$catalog.owner
if ($owner -notmatch '^[a-zA-Z0-9][a-zA-Z0-9-]{0,38}$' -or $catalog.schema -ne 1) { throw '仓库清单的账号或版本格式不对' }
$items = @($catalog.repositories)
if (-not $items.Count) {throw '清单为空'}
$seen = @{}
foreach ($r in $items) {
    if ($r.name -isnot [string] -or $r.name -cnotmatch '\A[a-z0-9][a-z0-9-]{0,80}\z' -or $r.name -match '^(aux|con|prn|nul|com[1-9]|lpt[1-9])$' -or
        $r.visibility -cnotin @('public','private') -or $r.branch -cne 'main' -or $seen.ContainsKey($r.name)) {
        throw '仓库名称、可见性或分支不符合清单约定'
    }
    $seen[$r.name] = $true
}
if ($PSBoundParameters.ContainsKey('Project') -and [String]::IsNullOrWhiteSpace($Project)) { throw '请选择具体项目名称' }
if ($Project) {
    $items = @($items | Where-Object { $_.name -eq $Project })
    if ($PSBoundParameters.ContainsKey('Scope') -and $Scope -ne 'All') { $items = @($items | Where-Object {$_.visibility -eq $Scope}) }
} elseif ($Scope -ne 'All') {
    $items = @($items | Where-Object {$_.visibility -eq $Scope})
}
if (-not $items.Count) { throw '没有匹配的项目。请先运行 -Action Plan -Scope All。' }
$base = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
if ($Action -eq 'Plan') {
    Write-Host ("账号 {0} ｜ 目标 {1} ｜ 共 {2} 个项目。预览不联网，不创建目录。" -f $owner,$base,$items.Count)
    $items | Select-Object name,label,visibility,branch | Format-Table -AutoSize
    exit 0
}
$null = Get-Command git -CommandType Application -ErrorAction Stop
$locked = @{}
if ($Action -in @('Freeze','Restore') -and -not $LockFile) { throw '请用 -LockFile 指定独立的版本清单文件' }
if ($LockFile) {
    $LockFile = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($LockFile)
    if ($Action -eq 'Freeze') {
        if (Test-Path -LiteralPath $LockFile) { throw '版本清单已存在，请为新批次另取文件名' }
        if (-not (Test-Path -LiteralPath (Split-Path -Parent $LockFile) -PathType Container)) { throw '请先建立版本清单所在文件夹' }
    } elseif ($Action -in @('Restore','Verify')) {
        $lock = Get-Content -LiteralPath $LockFile -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($lock.schema -ne 1 -or $lock.owner -ne $owner) { throw '版本清单与目标账号不符' }
        foreach ($record in $lock.repositories) {
            if ($record.commit -notmatch '^[a-f0-9]{40}$' -or $locked.ContainsKey($record.name)) { throw '版本清单有重复或格式错误' }
            $locked[$record.name] = $record.commit
        }
        foreach ($r in $items) { if (-not $locked.ContainsKey($r.name)) { throw ('版本清单缺少 ' + $r.name) } }
    } else { throw '只有 Freeze、Restore、Verify 可以使用 -LockFile' }
}
if (-not (Test-Path -LiteralPath $base)) {
    if ($Action -in @('Freeze','Verify')) { throw '目标目录不存在，无法核对' }
    $null = [IO.Directory]::CreateDirectory($base)
}
Assert-OrdinaryFolder $base
$results = @()
$versions = @()
$failed = 0
foreach ($r in $items) {
    $repo = [string]$r.name
    $url = "https://github.com/$owner/$repo.git"
    $dir = Join-Path $base $repo
    try {
        $existed = Test-Path -LiteralPath $dir
        if ($existed) {
            Assert-Checkout $dir $url
        } elseif ($Action -in @('Verify','Freeze')) { throw '本机缺少此仓库' }
        $target = ''
        if ($locked.ContainsKey($repo)) { $target = $locked[$repo] }
        else {
            $remote = @(Invoke-ProjectGit -Arguments @('ls-remote','--exit-code','--refs',$url,'refs/heads/main') -Hint '远端 main 不可读，请检查是否已发布、账号权限和网络')
            if ($remote.Count -ne 1 -or $remote[0] -notmatch '^([a-f0-9]{40})\s+refs/heads/main$') { throw 'main 分支返回异常' }
            $target = $Matches[1]
        }
        $state = '一致'
        if (-not $existed) {
            if ($Action -eq 'Restore') {
                $null = Invoke-ProjectGit -Arguments @('clone','--quiet','--no-checkout','--',$url,$dir) -Hint '仓库拉取失败'
                $null = Invoke-ProjectGit -Arguments @('-C',$dir,'cat-file','-e',($target+'^{commit}')) -Hint '远端历史中缺少指定提交，需从保留的版本或备份恢复'
                $null = Invoke-ProjectGit -Arguments @('-C',$dir,'switch','--quiet','--detach',$target) -Hint '无法切换到指定提交'
                $state = '已按清单恢复'
            } else {
                $null = Invoke-ProjectGit -Arguments @('clone','--quiet','--branch','main','--',$url,$dir) -Hint '克隆失败，请核对目标目录、网络和权限'
                $state = '已拉取'
            }
        } elseif ($Action -eq 'Sync') {
            $current = [string](Invoke-ProjectGit -Arguments @('-C',$dir,'symbolic-ref','--quiet','--short','HEAD') -Hint '当前处于固定版本，未执行更新')
            if ($current -ne 'main') { throw '正在开发分支，未执行更新' }
            if ((Get-HeadId $dir) -ne $target) {
                $null = Invoke-ProjectGit -Arguments @('-C',$dir,'fetch','--quiet','--no-tags','origin','refs/heads/main') -Hint '获取 main 失败'
                $fetched = [string](Invoke-ProjectGit -Arguments @('-C',$dir,'rev-parse','FETCH_HEAD'))
                if ($fetched -ne $target) { throw '远端版本刚发生变化，请重试' }
                $null = Invoke-ProjectGit -Arguments @('-C',$dir,'merge-base','--is-ancestor','HEAD',$target) -Hint '本机有独立提交或分支已分叉，不自动合并'
                $null = Invoke-ProjectGit -Arguments @('-C',$dir,'-c','merge.autoStash=false','merge','--no-overwrite-ignore','--ff-only','--no-edit',$target) -Hint '无法安全快进，请检查本地忽略文件有无同名冲突'
                $state = '已快进'
            }
        }
        Assert-Checkout $dir $url
        $currentId = Get-HeadId $dir
        if ($currentId -ne $target) {
            if ($Action -eq 'Clone') { throw '本机版本与远端不同，未覆盖。需要更新时请使用 Sync' }
            if ($Action -eq 'Restore') { throw '已有不同版本，未覆盖。请换一个空目录恢复' }
            throw '本地提交与目标提交不符'
        }
        Assert-ReadableSource $dir
        $versions += [pscustomobject]@{name=$repo;commit=$currentId}
        $results += [pscustomobject]@{Project=$repo;Result=$state;Commit=$currentId.Substring(0,10)}
        Write-Host ("[OK] {0}  {1}  {2}" -f $repo,$state,$currentId.Substring(0,10)) -ForegroundColor Green
    } catch {
        $failed++
        Write-Host ("[!] {0}  {1}" -f $repo,$_.Exception.Message) -ForegroundColor Yellow
    }
}
Write-Host ("通过 {0} 个，未通过 {1} 个。仅核对 Git 源码，不代表数据、依赖和功能已恢复。" -f $results.Count,$failed)
if ($failed -gt 0) { exit 1 }
if ($Action -eq 'Freeze') {
    $text = [pscustomobject]@{schema=1;owner=$owner;created_utc=[DateTime]::UtcNow.ToString('o');repositories=$versions} | ConvertTo-Json -Depth 6
    $bytes = [Text.Encoding]::UTF8.GetBytes($text)
    $stream = [IO.File]::Open($LockFile,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try { $stream.Write($bytes,0,$bytes.Length) } finally { $stream.Dispose() }
    Write-Host ("已写入版本清单 " + $LockFile)
}
exit 0
