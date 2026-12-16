#requires -Version 5.1
<#
.SYNOPSIS
    卸载「每天 02:00 重启 SnowLuma」计划任务。
#>
[CmdletBinding()]
param(
    [string]$TaskName = 'SnowLuma每日重启'
)

$ErrorActionPreference = 'Stop'
$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if (-not $task) {
    Write-Host "未找到计划任务：$TaskName（无需卸载）"
    exit 0
}
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
Write-Host "已卸载计划任务：$TaskName"
