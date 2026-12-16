#requires -Version 5.1
<#
.SYNOPSIS
    Isolated regression tests for ..\snowluma_restart.ps1.
.DESCRIPTION
    Compiles a tiny fake node.exe in a temporary directory under this tests folder.
    It never targets the real SnowLuma installation.
    All test files and processes stay inside this folder; cleanup runs in finally.
#>
[CmdletBinding()]
param([switch]$KeepSandbox)

$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$restart = Join-Path (Split-Path -Parent $here) 'snowluma_restart.ps1'
$psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$csc = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$runRoot = Join-Path $here ('.tmp-test-' + [Guid]::NewGuid().ToString('N').Substring(0, 8))
$results = New-Object System.Collections.ArrayList
$decoy = $null
$decoyChildIds = @()
$sandboxCreated = $false
$exitCode = 0

function Add-Check {
    param([string]$Name, [bool]$Ok, [string]$Detail = '')
    [void]$results.Add([pscustomobject]@{ Name = $Name; Ok = $Ok; Detail = $Detail })
    if ($Ok) { Write-Host ("[PASS] {0} {1}" -f $Name, $Detail) }
    else { Write-Host ("[FAIL] {0} {1}" -f $Name, $Detail); $script:exitCode = 1 }
}

function Get-DirNodes {
    param([string]$Dir)
    $expected = [IO.Path]::GetFullPath((Join-Path $Dir 'node.exe'))
    return @(Get-CimInstance Win32_Process | Where-Object {
        $_.Name -ieq 'node.exe' -and $_.ExecutablePath -and ([string]::Equals([IO.Path]::GetFullPath([string]$_.ExecutablePath), $expected, [StringComparison]::OrdinalIgnoreCase))
    })
}

function Get-PidText {
    param($Procs)
    return ((@($Procs | ForEach-Object { [int]$_.ProcessId } | Sort-Object) | ForEach-Object { [string]$_ }) -join ',')
}

function Invoke-Restart {
    param([string[]]$Arguments)
    $output = & $psExe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $restart @Arguments 2>&1
    $code = $LASTEXITCODE
    $script:lastOutput = ($output | Out-String)
    return $code
}

try {
    if (-not (Test-Path -LiteralPath $csc -PathType Leaf)) { throw "Compiler not found: $csc" }
    New-Item -ItemType Directory -Path $runRoot -Force | Out-Null
    $sandboxCreated = $true

    $fakeBase = Join-Path $runRoot 'fake-node.exe'
    $compileOut = & $csc /nologo /target:exe "/out:$fakeBase" (Join-Path $here 'fake-node.cs') 2>&1
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $fakeBase -PathType Leaf)) { throw ("Compile failed: " + ($compileOut | Out-String)) }

    $dirA = Join-Path $runRoot 'targetA'
    $dirB = Join-Path $runRoot 'outsideB'
    $dirFallback = Join-Path $runRoot 'fallbackBundled'
    $dirLauncher = Join-Path $runRoot 'fallbackLauncher'
    foreach ($d in @($dirA, $dirB, $dirFallback, $dirLauncher)) {
        New-Item -ItemType Directory -Path $d -Force | Out-Null
        Copy-Item -LiteralPath $fakeBase -Destination (Join-Path $d 'node.exe')
        Set-Content -LiteralPath (Join-Path $d 'index.mjs') -Value '// fake SnowLuma entry for isolated restart tests' -Encoding ASCII
    }
    Set-Content -LiteralPath (Join-Path $dirLauncher 'launcher.bat') -Value @('@echo off', 'cd /d "%~dp0"', '"%~dp0node.exe" ./index.mjs') -Encoding ASCII

    $nodeA = Join-Path $dirA 'node.exe'
    $nodeB = Join-Path $dirB 'node.exe'

    # Parent starts ./index.mjs and spawns an absolute-path child: same shape as real SnowLuma.
    Start-Process -FilePath $nodeA -ArgumentList './index.mjs' -WorkingDirectory $dirA -WindowStyle Hidden | Out-Null
    Start-Process -FilePath $nodeB -ArgumentList './index.mjs' -WorkingDirectory $dirB -WindowStyle Hidden | Out-Null
    Start-Sleep -Milliseconds 1800

    $aBefore = @(Get-DirNodes $dirA)
    $bBefore = @(Get-DirNodes $dirB)
    Add-Check 'fake SnowLuma A has parent and child' ($aBefore.Count -eq 2) ((Get-PidText $aBefore))
    Add-Check 'fake SnowLuma outside B has parent and child' ($bBefore.Count -eq 2) ((Get-PidText $bBefore))
    if ($aBefore.Count -ne 2 -or $bBefore.Count -ne 2) { throw 'Fake process setup failed; aborting destructive checks.' }
    $aOldIds = @($aBefore | ForEach-Object { [int]$_.ProcessId })
    $bOldIds = @($bBefore | ForEach-Object { [int]$_.ProcessId })

    # A non-SnowLuma process whose command line deliberately contains both old trigger words.
    $decoyArgs = '/d /c "title snowluma_index.mjs_decoy & ping -n 180 127.0.0.1 >nul"'
    $decoy = Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\cmd.exe') -ArgumentList $decoyArgs -WindowStyle Hidden -PassThru
    Start-Sleep -Milliseconds 700
    $decoyCim = @(Get-CimInstance Win32_Process | Where-Object { [int]$_.ProcessId -eq $decoy.Id })
    $decoyChildIds = @(Get-CimInstance Win32_Process | Where-Object { [int]$_.ParentProcessId -eq $decoy.Id } | ForEach-Object { [int]$_.ProcessId })
    $decoyMatchesTrigger = ($decoyCim.Count -eq 1 -and [string]$decoyCim[0].CommandLine -match 'snowluma' -and [string]$decoyCim[0].CommandLine -match 'index\.mjs')
    Add-Check 'unrelated cmd decoy is alive and contains snowluma + index.mjs' $decoyMatchesTrigger ("PID=" + $decoy.Id)

    $logA = Join-Path $runRoot 'restartA.log'
    $configA = Join-Path $runRoot 'pathA.txt'
    $markerA = Join-Path $dirA 'fake-node.log'
    $markerLinesBefore = @(Get-Content -LiteralPath $markerA -Encoding UTF8).Count

    # 1) DryRun must report the plan without killing anything.
    $code = Invoke-Restart -Arguments @('-InstallDir', $dirA, '-ConfigFile', $configA, '-LogFile', $logA, '-StartWaitSeconds', '2', '-DryRun')
    Start-Sleep -Milliseconds 500
    $aAfterDry = @(Get-DirNodes $dirA)
    $bAfterDry = @(Get-DirNodes $dirB)
    Add-Check 'DryRun exit code 0' ($code -eq 0) ("code=$code")
    Add-Check 'DryRun leaves target A and outside B untouched' (((Get-PidText $aAfterDry) -eq (Get-PidText $aBefore)) -and ((Get-PidText $bAfterDry) -eq (Get-PidText $bBefore)))
    Add-Check 'DryRun does not create config' (-not (Test-Path -LiteralPath $configA))
    $logAtext = Get-Content -LiteralPath $logA -Raw -Encoding UTF8
    Add-Check 'DryRun log identifies planned PIDs and original command' ($logAtext -match 'DryRun：将结束进程' -and $logAtext.Contains(([string]$aOldIds[0])) -and $logAtext.Contains('./index.mjs'))

    # 2) Real restart A: old A parent+child die; new A process tree runs same exe/args/CWD; B and decoy survive.
    $code = Invoke-Restart -Arguments @('-InstallDir', $dirA, '-ConfigFile', $configA, '-LogFile', $logA, '-StartWaitSeconds', '2')
    Start-Sleep -Milliseconds 500
    $aAfter = @(Get-DirNodes $dirA)
    $bAfter = @(Get-DirNodes $dirB)
    Add-Check 'restart A exit code 0' ($code -eq 0) ("code=$code")
    $aAfterIds = @($aAfter | ForEach-Object { [int]$_.ProcessId })
    $overlap = @($aAfterIds | Where-Object { $aOldIds -contains $_ })
    Add-Check 'old A parent+child are gone' (($aAfterIds.Count -ge 1) -and ($overlap.Count -eq 0) -and (@($aOldIds | Where-Object { $aAfterIds -contains $_ }).Count -eq 0)) ("old=$($aOldIds -join ',') new=$($aAfterIds -join ',')")
    Add-Check 'new A parent and child are alive' ($aAfter.Count -eq 2) ((Get-PidText $aAfter))
    Add-Check 'outside B parent+child survive' ((Get-PidText $bAfter) -eq (Get-PidText $bBefore)) ((Get-PidText $bAfter))
    Add-Check 'unrelated cmd decoy survives' ([bool](Get-Process -Id $decoy.Id -ErrorAction SilentlyContinue)) ("PID=" + $decoy.Id)
    $markerLinesAfter = @(Get-Content -LiteralPath $markerA -Encoding UTF8)
    $newMarkerLines = @($markerLinesAfter | Select-Object -Skip $markerLinesBefore)
    $allNewInDir = ($newMarkerLines.Count -ge 2)
    foreach ($ln in $newMarkerLines) { if (-not $ln.Contains('cwd=' + $dirA)) { $allNewInDir = $false } }
    $rootReplay = @($newMarkerLines | Where-Object { $_.Contains('args=./index.mjs ') }).Count -ge 1
    Add-Check 'new A process received original ./index.mjs command and correct CWD' ($allNewInDir -and $rootReplay) ("newMarkerLines=" + $newMarkerLines.Count)
    $logAtext = Get-Content -LiteralPath $logA -Raw -Encoding UTF8
    $successPidsLogged = $true
    foreach ($procId in $aAfterIds) { if (-not $logAtext.Contains(("{0}(node.exe)" -f $procId))) { $successPidsLogged = $false } }
    Add-Check 'restart log records success with actual new PIDs' ($logAtext -match '重启成功：当前进程' -and $successPidsLogged) ("new=" + ($aAfterIds -join ','))
    $savedDir = ''; if (Test-Path -LiteralPath $configA) { $savedDir = ([string](Get-Content -LiteralPath $configA -TotalCount 1 -Encoding UTF8)).Trim() }
    Add-Check 'config file records target dir' ($savedDir -eq $dirA) $savedDir

    # 3) Invalid directory: exit 2, no config written, unrelated processes remain.
    $missingDir = Join-Path $runRoot 'does-not-exist'
    $logMissing = Join-Path $runRoot 'missing.log'
    $configMissing = Join-Path $runRoot 'missing.txt'
    $code = Invoke-Restart -Arguments @('-InstallDir', $missingDir, '-ConfigFile', $configMissing, '-LogFile', $logMissing, '-StartWaitSeconds', '1', '-DryRun')
    Add-Check 'missing directory exits 2 without writing config' ($code -eq 2 -and -not (Test-Path -LiteralPath $configMissing)) ("code=$code")
    Add-Check 'missing directory logs actionable Chinese error' ((Get-Content -LiteralPath $logMissing -Raw -Encoding UTF8) -match '未找到 SnowLuma 目录')

    # 4) No running target: bundled node.exe fallback starts new process.
    $logFallback = Join-Path $runRoot 'fallback.log'
    $configFallback = Join-Path $runRoot 'fallback.txt'
    $code = Invoke-Restart -Arguments @('-InstallDir', $dirFallback, '-ConfigFile', $configFallback, '-LogFile', $logFallback, '-StartWaitSeconds', '2')
    $fallbackProcs = @(Get-DirNodes $dirFallback)
    $fallbackLog = Get-Content -LiteralPath $logFallback -Raw -Encoding UTF8
    $fallbackLines = @(Get-Content -LiteralPath (Join-Path $dirFallback 'fake-node.log') -Encoding UTF8)
    $fallbackLaunchOk = @($fallbackLines | Where-Object { $_.Contains('args=index.mjs ') -and $_.Contains('cwd=' + $dirFallback) }).Count -ge 1
    Add-Check 'bundled node.exe fallback succeeds when none running' ($code -eq 0 -and $fallbackProcs.Count -ge 1 -and $fallbackLaunchOk -and $fallbackLog -match '已通过自带 node.exe 启动 index.mjs') ("code=$code procs=" + (Get-PidText $fallbackProcs))
    Add-Check 'fallback leaves A and B untouched' (((Get-PidText @(Get-DirNodes $dirA)) -eq (Get-PidText $aAfter)) -and ((Get-PidText @(Get-DirNodes $dirB)) -eq (Get-PidText $bBefore)))

    # 5) launcher.bat fallback (priority over bundled node.exe) also starts target from its directory.
    $logLauncher = Join-Path $runRoot 'launcher.log'
    $configLauncher = Join-Path $runRoot 'launcher.txt'
    $code = Invoke-Restart -Arguments @('-InstallDir', $dirLauncher, '-ConfigFile', $configLauncher, '-LogFile', $logLauncher, '-StartWaitSeconds', '2')
    $launcherProcs = @(Get-DirNodes $dirLauncher)
    $launcherLog = Get-Content -LiteralPath $logLauncher -Raw -Encoding UTF8
    $launcherMarker = @(Get-Content -LiteralPath (Join-Path $dirLauncher 'fake-node.log') -Encoding UTF8 -ErrorAction SilentlyContinue)
    $launcherCwdOk = @($launcherMarker | Where-Object { $_.Contains('cwd=' + $dirLauncher) }).Count -ge 1
    Add-Check 'launcher.bat fallback starts process in install dir' ($code -eq 0 -and $launcherProcs.Count -ge 1 -and $launcherLog -match '已通过 launcher.bat 启动' -and $launcherCwdOk) ("code=$code procs=" + (Get-PidText $launcherProcs))
}
catch {
    Add-Check 'test harness completed without exception' $false ($_.Exception.Message + ' @ ' + $_.InvocationInfo.ScriptLineNumber)
}
finally {
    if ($sandboxCreated -and (Test-Path -LiteralPath $runRoot)) {
        $prefix = [IO.Path]::GetFullPath($runRoot).TrimEnd('\') + '\'
        $all = @(Get-CimInstance Win32_Process)
        $toStop = New-Object System.Collections.ArrayList

        # Fake executables always live under this run's sandbox.
        foreach ($p in $all) {
            if ([int]$p.ProcessId -eq $PID -or -not $p.ExecutablePath) { continue }
            try { $exe = [IO.Path]::GetFullPath([string]$p.ExecutablePath) } catch { continue }
            if ($exe.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) { [void]$toStop.Add([int]$p.ProcessId) }
        }
        # Launcher cmd.exe copies started from this sandbox (never touches other cmd processes).
        foreach ($p in $all) {
            if ([int]$p.ProcessId -ne $PID -and $p.Name -ieq 'cmd.exe' -and [string]$p.CommandLine -and ([string]$p.CommandLine).IndexOf($runRoot, [StringComparison]::OrdinalIgnoreCase) -ge 0) { [void]$toStop.Add([int]$p.ProcessId) }
        }
        # Hidden decoy cmd and its ping child launched by this test only.
        if ($decoy) { [void]$toStop.Add([int]$decoy.Id) }
        foreach ($childId in @($decoyChildIds)) { [void]$toStop.Add([int]$childId) }
        foreach ($p in $all) {
            if ($decoy -and [int]$p.ParentProcessId -eq [int]$decoy.Id) { [void]$toStop.Add([int]$p.ProcessId) }
        }
        foreach ($procId in @($toStop | Select-Object -Unique)) {
            if ($procId -ne $PID) { Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue }
        }
        Start-Sleep -Milliseconds 500
        if (-not $KeepSandbox) {
            $full = [IO.Path]::GetFullPath($runRoot)
            $allowedParent = [IO.Path]::GetFullPath($here).TrimEnd('\') + '\'
            if ($full.StartsWith($allowedParent, [StringComparison]::OrdinalIgnoreCase) -and (Split-Path -Leaf $full) -like '.tmp-test-*') {
                Remove-Item -LiteralPath $full -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
    }
}

$passed = @($results | Where-Object { $_.Ok }).Count
$failed = @($results | Where-Object { -not $_.Ok }).Count
Write-Host ("RESULT passed={0} failed={1} sandbox={2}" -f $passed, $failed, $(if ($KeepSandbox) { $runRoot } else { 'removed' }))
exit $exitCode
