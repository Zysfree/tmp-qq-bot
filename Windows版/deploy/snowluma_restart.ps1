#requires -Version 5.1
<#
.SYNOPSIS
    重启 SnowLuma 进程（关闭后重新启动），供「每天 02:00 定时重启」计划任务调用。

.DESCRIPTION
    1. 找到运行指定安装目录内 index.mjs 的 SnowLuma node 进程（含其子进程）。
    2. 记录根进程原来的启动命令（可执行文件 + 参数），只强制结束目标目录内的 SnowLuma 进程。
    3. 确认旧进程退出后，等待 2 秒，用原来的命令和安装目录重新启动。
    4. 确认出现新的 SnowLuma 进程；失败时返回非 0 退出码，不把旧进程误报成重启成功。
    5. 全程追加写入 snowluma_restart.log。

    安全边界：只匹配「可执行文件位于安装目录的 node.exe / SnowLuma.exe」，或命令行明确
    运行该目录 index.mjs 的 node 进程。不会按命令行里的 snowluma / index.mjs 字样杀其它进程。

.PARAMETER InstallDir
    SnowLuma 安装目录（含 index.mjs / launcher.bat）。不填时：
    优先读取同目录的 snowluma_path.txt；否则自动从运行中的进程推断。

.PARAMETER DryRun
    只打印“将会结束哪些进程 / 将会如何启动”，不实际执行。

.EXAMPLE
    .\snowluma_restart.ps1 -DryRun
    .\snowluma_restart.ps1 -InstallDir "D:\SnowLuma"
#>
[CmdletBinding()]
param(
    [string]$InstallDir = "",
    [string]$ConfigFile = "",
    [string]$LogFile = "",
    [ValidateRange(0, 300)]
    [int]$StartWaitSeconds = 8,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $ConfigFile) { $ConfigFile = Join-Path $scriptDir 'snowluma_path.txt' }
if (-not $LogFile) { $LogFile = Join-Path $scriptDir 'snowluma_restart.log' }

function Write-Log {
    param([string]$Message)
    $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    Write-Host $line
    try {
        Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8 -ErrorAction Stop
    } catch {
        # 日志写不进去不影响主流程
    }
}

function Get-NormalizedPath {
    param([string]$PathText)
    if ([string]::IsNullOrWhiteSpace($PathText)) { return '' }
    $p = $PathText.Trim().Trim('"')
    try { $p = [IO.Path]::GetFullPath($p) } catch { }
    return $p.TrimEnd('\')
}

function Test-SamePath {
    param([string]$PathA, [string]$PathB)
    if ([string]::IsNullOrWhiteSpace($PathA) -or [string]::IsNullOrWhiteSpace($PathB)) { return $false }
    return [string]::Equals((Get-NormalizedPath $PathA), (Get-NormalizedPath $PathB), [StringComparison]::OrdinalIgnoreCase)
}

function Get-ProcTable {
    try {
        return @(Get-CimInstance Win32_Process -ErrorAction Stop)
    } catch {
        try {
            return @(Get-WmiObject Win32_Process -ErrorAction Stop)
        } catch {
            return @(Get-Process -ErrorAction SilentlyContinue | ForEach-Object {
                $exe = ''
                try { $exe = $_.Path } catch { }
                [pscustomobject]@{
                    ProcessId = $_.Id
                    ParentProcessId = 0
                    Name = $_.ProcessName
                    CommandLine = ''
                    ExecutablePath = $exe
                }
            })
        }
    }
}

function Get-CommandLineArguments {
    param([string]$CommandLine, [string]$ExePath)
    if ([string]::IsNullOrWhiteSpace($CommandLine)) { return '' }
    $cl = $CommandLine.TrimStart()
    $exe = ''
    if ($ExePath) { $exe = $ExePath.Trim() }

    # 最可靠的情况：命令行以带引号的可执行文件全路径开头。
    if ($cl.StartsWith('"')) {
        $end = $cl.IndexOf('"', 1)
        if ($end -gt 0) {
            $first = $cl.Substring(1, $end - 1)
            if (-not $exe -or (Test-SamePath $first $exe)) {
                return $cl.Substring($end + 1).Trim()
            }
        }
    }
    # 不带引号但仍以可执行文件全路径开头。
    if ($exe -and $cl.StartsWith($exe, [StringComparison]::OrdinalIgnoreCase)) {
        return $cl.Substring($exe.Length).Trim()
    }
    # 兜底：去掉最前面的可执行文件名（可能带引号）。
    return ($cl -replace '^\s*(".*?"|\S+)\s*', '').Trim()
}

function Test-CommandLineTargetsIndex {
    # 供「系统 node.exe 运行本目录 index.mjs」的部署方式使用；只接受绝对脚本路径，避免误匹配。
    param([string]$CommandLine, [string]$Dir)
    if ([string]::IsNullOrWhiteSpace($CommandLine)) { return $false }
    $indexPath = Join-Path (Get-NormalizedPath $Dir) 'index.mjs'
    $pattern = '(?i)"([^"]*index\.mjs)"|(?:^|\s)([A-Za-z]:[^"\s]*index\.mjs|\\\\[^"\s]*index\.mjs)'
    foreach ($m in [regex]::Matches($CommandLine, $pattern)) {
        if ($m.Groups[1].Success) { $candidate = $m.Groups[1].Value } else { $candidate = $m.Groups[2].Value }
        if ($candidate -and (Test-SamePath $candidate $indexPath)) { return $true }
    }
    return $false
}

function Get-SnowLumaProcs {
    param([string]$Dir)

    $dirNorm = Get-NormalizedPath $Dir
    if (-not $dirNorm) { return @() }
    $nodePath = Join-Path $dirNorm 'node.exe'
    $appPath = Join-Path $dirNorm 'SnowLuma.exe'

    $matched = New-Object System.Collections.ArrayList
    foreach ($p in @(Get-ProcTable)) {
        $procId = 0
        if (-not [int]::TryParse([string]$p.ProcessId, [ref]$procId)) { continue }
        if ($procId -eq $PID) { continue }

        $name = ([string]$p.Name).Trim()
        $exe = Get-NormalizedPath ([string]$p.ExecutablePath)
        $cl = [string]$p.CommandLine

        # 自带 node.exe：只有可执行文件确实位于目标安装目录内才命中。
        # 这同时覆盖 SnowLuma 父进程（./index.mjs）和它派生的 node 子进程（绝对路径 index.mjs）。
        $isBundledNode = (($name -match '^node(\.exe)?$') -and $exe -and (Test-SamePath $exe $nodePath))
        # 原生 SnowLuma.exe：同样要求完整路径匹配。
        $isApp = (($name -match '^SnowLuma(\.exe)?$') -and $exe -and (Test-SamePath $exe $appPath))
        # 系统 node.exe：要求命令行明确运行目标目录的 index.mjs（绝对路径）。
        $isExternalNode = (($name -match '^node(\.exe)?$') -and $exe -and (Test-CommandLineTargetsIndex -CommandLine $cl -Dir $dirNorm))

        if ($isBundledNode -or $isApp -or $isExternalNode) { [void]$matched.Add($p) }
    }
    return $matched.ToArray()
}

function Find-LaunchProcess {
    # 找到真正跑 index.mjs 的 node 进程，优先父进程（原始启动命令），用它原样重启。
    param($Procs)
    $candidates = @($Procs | Where-Object {
        ([string]$_.Name -match '^node(\.exe)?$') -and ([string]$_.CommandLine -match '(?i)index\.mjs')
    })
    if ($candidates.Count -eq 0) { return $null }

    $ids = @($Procs | ForEach-Object { [int]$_.ProcessId })
    $roots = @($candidates | Where-Object { $ids -notcontains [int]$_.ParentProcessId })
    if ($roots.Count -gt 0) { return $roots[0] }
    return $candidates[0]
}

function Resolve-SnowLumaDir {
    param([string]$Given, [string]$Config)

    if ($Given) {
        $d = $Given.Trim().Trim('"')
    } elseif (Test-Path -LiteralPath $Config -PathType Leaf) {
        $d = ''
        try { $d = [string](Get-Content -LiteralPath $Config -TotalCount 1 -Encoding UTF8 -ErrorAction Stop) } catch { }
        if ($d) { $d = $d.Trim() }
    } else {
        $d = ''
    }

    if ($d) {
        if ($d -match '(?i)(index\.mjs|launcher\.bat|SnowLuma\.exe)$') {
            $d = Split-Path -Parent $d
        }
        return (Get-NormalizedPath $d)
    }

    # 从运行中的 node 进程推断安装目录。
    $procs = @(Get-ProcTable | Where-Object {
        [int]$_.ProcessId -ne $PID -and [string]$_.Name -match '^node(\.exe)?$' -and [string]$_.CommandLine -match '(?i)index\.mjs'
    })
    foreach ($p in $procs) {
        $exeDir = ''
        if ($p.ExecutablePath) { $exeDir = Split-Path -Parent ([string]$p.ExecutablePath) }
        if ($exeDir -and (Test-Path -LiteralPath (Join-Path $exeDir 'index.mjs') -PathType Leaf)) {
            return (Get-NormalizedPath $exeDir)
        }
        $cl = [string]$p.CommandLine
        if ($cl -match '"([^"]+index\.mjs)"') {
            $f = $Matches[1]
            if (Test-Path -LiteralPath $f -PathType Leaf) { return (Get-NormalizedPath (Split-Path -Parent $f)) }
        } elseif ($cl -match '(?:^|\s)([A-Za-z]:[^\s"]*index\.mjs)') {
            $f = $Matches[1]
            if (Test-Path -LiteralPath $f -PathType Leaf) { return (Get-NormalizedPath (Split-Path -Parent $f)) }
        }
    }
    return ''
}

Write-Log "===== SnowLuma 重启开始 (DryRun=$DryRun) ====="

$dir = Resolve-SnowLumaDir -Given $InstallDir -Config $ConfigFile
if (-not $dir -or -not (Test-Path -LiteralPath $dir -PathType Container)) {
    Write-Log "错误：未找到 SnowLuma 目录（参数/配置/运行中进程均无法确定）。请用 -InstallDir 指定含 index.mjs 的目录。"
    exit 2
}
Write-Log "SnowLuma 目录：$dir"

$procs = @(Get-SnowLumaProcs -Dir $dir)
$launchProc = Find-LaunchProcess -Procs $procs

$launchExe = ''
$launchArgs = ''
if ($launchProc) {
    $launchExe = [string]$launchProc.ExecutablePath
    $launchArgs = Get-CommandLineArguments -CommandLine ([string]$launchProc.CommandLine) -ExePath $launchExe
    Write-Log "检测到运行中：PID=$($launchProc.ProcessId) 可执行=$launchExe 参数=$launchArgs"
}

$oldIds = @($procs | ForEach-Object { [int]$_.ProcessId })
if ($procs.Count -gt 0) {
    $desc = (($procs | ForEach-Object { "{0}({1})" -f $_.ProcessId, $_.Name }) -join ', ')
    if ($DryRun) {
        Write-Log "DryRun：将结束进程：$desc"
    } else {
        Write-Log "将结束进程：$desc"
        foreach ($p in $procs) {
            $procId = [int]$p.ProcessId
            try {
                Stop-Process -Id $procId -Force -ErrorAction Stop
            } catch {
                if (Get-Process -Id $procId -ErrorAction SilentlyContinue) {
                    Write-Log "结束 $procId 失败：$($_.Exception.Message)"
                }
            }
        }

        # 等待旧进程完全退出（最多 8 秒）。仍存活则绝不再启动第二份。
        $remaining = @()
        for ($i = 0; $i -lt 16; $i++) {
            Start-Sleep -Milliseconds 500
            $remaining = @(Get-SnowLumaProcs -Dir $dir | Where-Object { $oldIds -contains [int]$_.ProcessId })
            if ($remaining.Count -eq 0) { break }
        }
        if ($remaining.Count -gt 0) {
            $leftDesc = (($remaining | ForEach-Object { "{0}({1})" -f $_.ProcessId, $_.Name }) -join ', ')
            Write-Log "重启失败：旧进程在 8 秒内未退出：$leftDesc；为避免出现两份 SnowLuma，未启动新进程。"
            exit 1
        }
    }
} else {
    Write-Log '未发现运行中的 SnowLuma 进程（直接尝试启动）'
}

if ($DryRun) {
    if ($launchExe) {
        Write-Log "DryRun：将以 $launchExe $launchArgs 启动（工作目录=$dir）"
    } elseif (Test-Path -LiteralPath (Join-Path $dir 'launcher.bat') -PathType Leaf) {
        Write-Log 'DryRun：将运行 launcher.bat 启动'
    } elseif (Test-Path -LiteralPath (Join-Path $dir 'node.exe') -PathType Leaf) {
        Write-Log 'DryRun：将用自带 node.exe 启动 index.mjs'
    } elseif (Test-Path -LiteralPath (Join-Path $dir 'SnowLuma.exe') -PathType Leaf) {
        Write-Log 'DryRun：将运行 SnowLuma.exe 启动'
    } elseif (Test-Path -LiteralPath (Join-Path $dir 'index.mjs') -PathType Leaf) {
        Write-Log 'DryRun：将用系统 node 启动 index.mjs'
    } else {
        Write-Log 'DryRun：未找到可用启动方式，实际运行时将退出码 3'
    }
    exit 0
}

Start-Sleep -Seconds 2

$launched = $false

# 1) 原命令回放：原可执行文件 + 原参数，工作目录=安装目录（隐藏窗口）。
if ($launchExe -and (Test-Path -LiteralPath $launchExe -PathType Leaf)) {
    try {
        if ($launchArgs) {
            Start-Process -FilePath $launchExe -ArgumentList $launchArgs -WorkingDirectory $dir -WindowStyle Hidden -ErrorAction Stop | Out-Null
        } else {
            Start-Process -FilePath $launchExe -WorkingDirectory $dir -WindowStyle Hidden -ErrorAction Stop | Out-Null
        }
        $launched = $true
        Write-Log "已启动：$launchExe $launchArgs"
    } catch {
        Write-Log "原启动命令执行失败：$($_.Exception.Message)；尝试备用启动方式。"
    }
}

# 2) launcher.bat
if (-not $launched) {
    $launcher = Join-Path $dir 'launcher.bat'
    if (Test-Path -LiteralPath $launcher -PathType Leaf) {
        try {
            $cmdExe = Join-Path $env:SystemRoot 'System32\cmd.exe'
            Start-Process -FilePath $cmdExe -ArgumentList @('/d', '/c', ('"' + $launcher + '"')) -WorkingDirectory $dir -WindowStyle Hidden -ErrorAction Stop | Out-Null
            $launched = $true
            Write-Log '已通过 launcher.bat 启动'
        } catch {
            Write-Log "通过 launcher.bat 启动失败：$($_.Exception.Message)；尝试备用启动方式。"
        }
    }
}

# 3) 自带 node.exe index.mjs
if (-not $launched) {
    $bundledNode = Join-Path $dir 'node.exe'
    if ((Test-Path -LiteralPath $bundledNode -PathType Leaf) -and (Test-Path -LiteralPath (Join-Path $dir 'index.mjs') -PathType Leaf)) {
        try {
            Start-Process -FilePath $bundledNode -ArgumentList 'index.mjs' -WorkingDirectory $dir -WindowStyle Hidden -ErrorAction Stop | Out-Null
            $launched = $true
            Write-Log '已通过自带 node.exe 启动 index.mjs'
        } catch {
            Write-Log "通过自带 node.exe 启动失败：$($_.Exception.Message)；尝试备用启动方式。"
        }
    }
}

# 4) SnowLuma.exe
if (-not $launched) {
    $appExe = Join-Path $dir 'SnowLuma.exe'
    if (Test-Path -LiteralPath $appExe -PathType Leaf) {
        try {
            Start-Process -FilePath $appExe -WorkingDirectory $dir -WindowStyle Hidden -ErrorAction Stop | Out-Null
            $launched = $true
            Write-Log '已通过 SnowLuma.exe 启动'
        } catch {
            Write-Log "通过 SnowLuma.exe 启动失败：$($_.Exception.Message)；尝试备用启动方式。"
        }
    }
}

# 5) 系统 node index.mjs
if (-not $launched -and (Test-Path -LiteralPath (Join-Path $dir 'index.mjs') -PathType Leaf)) {
    $nodeCmd = Get-Command node.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($nodeCmd) {
        try {
            Start-Process -FilePath $nodeCmd.Source -ArgumentList 'index.mjs' -WorkingDirectory $dir -WindowStyle Hidden -ErrorAction Stop | Out-Null
            $launched = $true
            Write-Log '已通过系统 node 启动 index.mjs'
        } catch {
            Write-Log "通过系统 node 启动失败：$($_.Exception.Message)"
        }
    }
}

if (-not $launched) {
    Write-Log '错误：找不到可用的启动方式（原命令/launcher.bat/自带 node.exe/SnowLuma.exe/系统 node 均不可用）'
    exit 3
}

if (-not (Test-Path -LiteralPath $ConfigFile -PathType Leaf)) {
    try { Set-Content -LiteralPath $ConfigFile -Value $dir -Encoding UTF8 -ErrorAction Stop } catch {
        Write-Log "提示：无法写入目录记录 $ConfigFile：$($_.Exception.Message)"
    }
}

Start-Sleep -Seconds $StartWaitSeconds
$now = @(Get-SnowLumaProcs -Dir $dir)
# 只承认新 PID，避免把未退出的旧进程误报成成功。
$fresh = @($now | Where-Object { $oldIds -notcontains [int]$_.ProcessId })
if ($fresh.Count -gt 0) {
    Write-Log ("重启成功：当前进程 " + (($fresh | ForEach-Object { "{0}({1})" -f $_.ProcessId, $_.Name }) -join ', '))
    exit 0
} else {
    Write-Log "重启失败：等待 $StartWaitSeconds 秒后未检测到新的 SnowLuma 进程，请检查启动方式/运行日志。"
    exit 1
}
