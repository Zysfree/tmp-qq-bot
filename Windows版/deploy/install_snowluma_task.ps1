#requires -Version 5.1
<#
.SYNOPSIS
    注册 Windows 计划任务：每天 02:00 重启 SnowLuma（关闭进程再启动）。

.DESCRIPTION
    把同目录的 snowluma_restart.ps1 注册为计划任务，触发时间默认每天 02:00。
    需要用「管理员身份」运行；计划任务以当前登录用户身份运行（QQ/SnowLuma 所在的桌面会话）。
    若 SnowLuma 不在自动识别的位置，用 -InstallDir 指定（含 index.mjs / launcher.bat 的目录）。

.EXAMPLE
    .\install_snowluma_task.ps1
    .\install_snowluma_task.ps1 -InstallDir "D:\SnowLuma"
    .\install_snowluma_task.ps1 -At "02:00" -TaskName "SnowLuma每日重启"
#>
[CmdletBinding()]
param(
    [string]$TaskName = 'SnowLuma每日重启',
    [string]$At = '02:00',
    [string]$InstallDir = '',
    [string]$ScriptPath = '',
    [string]$ConfigFile = ''
)

$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $ScriptPath) { $ScriptPath = Join-Path $scriptDir 'snowluma_restart.ps1' }
if (-not $ConfigFile) { $ConfigFile = Join-Path $scriptDir 'snowluma_path.txt' }
if (-not (Test-Path -LiteralPath $ScriptPath)) {
    Write-Host "错误：找不到重启脚本 $ScriptPath"
    exit 1
}

$isAdmin = $false
try {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $pr = New-Object Security.Principal.WindowsPrincipal($id)
    $isAdmin = $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
} catch { }
if (-not $isAdmin) {
    Write-Host '错误：请用管理员身份的 PowerShell 运行本脚本（右键“以管理员身份运行”）。'
    exit 1
}

if ($InstallDir) {
    $InstallDir = $InstallDir.TrimEnd('\')
    Set-Content -LiteralPath $ConfigFile -Value $InstallDir -Encoding UTF8
    Write-Host "已写入 SnowLuma 目录：$ConfigFile -> $InstallDir"
}

$actionArgs = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$ScriptPath`""
if ($InstallDir) { $actionArgs += " -InstallDir `"$InstallDir`"" }
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $actionArgs -WorkingDirectory $scriptDir
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
$user = ''
try { $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name } catch { }
if (-not $user) { $user = "$env:USERDOMAIN\$env:USERNAME" }
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest

try {
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description '每天定时重启 SnowLuma（关闭进程再启动）' -Force | Out-Null
} catch {
    Write-Host "注册失败：$($_.Exception.Message)"
    exit 1
}

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($task) {
    $info = Get-ScheduledTaskInfo -TaskName $TaskName
    Write-Host "✔ 计划任务已注册：$TaskName"
    Write-Host "  触发时间：每天 $At"
    Write-Host "  运行身份：$user（仅在该用户登录时运行）"
    Write-Host "  执行：powershell.exe $actionArgs"
    Write-Host "  下次运行：$($info.NextRunTime)"
} else {
    Write-Host '注册后未能读取到任务，请检查任务计划程序。'
    exit 1
}
Write-Host ''
Write-Host '立即试运行一次：'
Write-Host "  Start-ScheduledTask -TaskName '$TaskName'"
Write-Host '卸载：'
Write-Host "  Unregister-ScheduledTask -TaskName '$TaskName' -Confirm:`$false"
