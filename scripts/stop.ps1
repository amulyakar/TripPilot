<#
.SYNOPSIS
    Stop the TripPilot API and web UI started by start.ps1.

.DESCRIPTION
    Stops exactly the processes recorded in logs\api.pid and logs\web.pid, with
    all of their children (uvicorn --reload runs a reloader and a worker; Vite
    runs under node), then verifies the API and UI ports are free.

    A PID file is only trusted if the process still has the start time recorded
    next to the PID, so a recycled PID can never get an unrelated program killed.
    If a port is still held afterwards, it is only released when its owner is
    provably this project's leftover (its executable or command line is inside
    this folder, or it is uvicorn serving agentflow.api.main). Anything else is
    reported and left alone.

    MongoDB is never touched.

.PARAMETER ApiPort
    The API port to verify. Default 8000.

.PARAMETER UiPort
    The UI port to verify. Default 5173.

.PARAMETER Quiet
    Print nothing unless something is wrong.

.EXAMPLE
    .\scripts\stop.ps1
#>
[CmdletBinding()]
param(
    [int]$ApiPort = 8000,
    [int]$UiPort = 5173,
    [switch]$Quiet
)

$ErrorActionPreference = 'Continue'

$Root = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $Root 'logs'
$failed = $false

function Say([string]$Text, [string]$Color = 'Gray') {
    if (-not $Quiet) { Write-Host $Text -ForegroundColor $Color }
}

function Stop-Tree([int]$ProcessId) {
    # taskkill /T ends the whole tree, which is the only reliable way to stop
    # uvicorn's reloader together with its worker on Windows.
    $null = & taskkill.exe /PID $ProcessId /T /F 2>&1
}

function Get-PortListeners([int]$Port) {
    @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique)
}

function Test-OursByCommandLine([int]$ProcessId) {
    $info = Get-CimInstance Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction SilentlyContinue
    if (-not $info) { return $false }
    $rootPattern = [regex]::Escape($Root)
    if ($info.ExecutablePath -and ($info.ExecutablePath -match "^$rootPattern")) { return $true }
    if ($info.CommandLine -and ($info.CommandLine -match $rootPattern)) { return $true }
    if ($info.CommandLine -and ($info.CommandLine -match 'agentflow\.api\.main')) { return $true }
    return $false
}

# --- 1. the processes this project started -------------------------------------------------

foreach ($name in @('api', 'web')) {
    $file = Join-Path $LogDir "$name.pid"
    if (-not (Test-Path -LiteralPath $file)) {
        Say "$name : no PID file (not started by start.ps1, or already stopped)"
        continue
    }
    $lines = @(Get-Content -LiteralPath $file)
    $proc = $null
    if ($lines.Count -ge 2) { $proc = Get-Process -Id ([int]$lines[0]) -ErrorAction SilentlyContinue }
    $same = $false
    if ($proc) {
        try { $same = ($proc.StartTime.ToUniversalTime().ToString('o') -eq $lines[1]) } catch { $same = $false }
    }
    if ($proc -and $same) {
        Stop-Tree $proc.Id
        Say "$name : stopped PID $($proc.Id) and its children" 'Green'
    } else {
        Say "$name : recorded process is gone; clearing the stale PID file"
    }
    Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue
}

# --- 2. verify the ports, release this project's leftovers ---------------------------------------

$deadline = (Get-Date).AddSeconds(10)
foreach ($port in @($ApiPort, $UiPort)) {
    while ((Get-PortListeners $port).Count -gt 0 -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 400 }

    foreach ($owner in (Get-PortListeners $port)) {
        if (Test-OursByCommandLine $owner) {
            Say "port $port : releasing a leftover process of this project (PID $owner)" 'Yellow'
            Stop-Tree $owner
        } else {
            $other = Get-Process -Id $owner -ErrorAction SilentlyContinue
            Write-Host "port $port : held by $($other.ProcessName) (PID $owner), which is not part of this project; leaving it alone." -ForegroundColor Yellow
        }
    }

    $until = (Get-Date).AddSeconds(8)
    while ((Get-PortListeners $port).Count -gt 0 -and (Get-Date) -lt $until) { Start-Sleep -Milliseconds 400 }

    if ((Get-PortListeners $port).Count -eq 0) {
        Say "port $port : free" 'Green'
    } else {
        Write-Host "port $port : STILL IN USE" -ForegroundColor Red
        $failed = $true
    }
}

if ($failed) { exit 1 }
Say 'TripPilot is stopped. (MongoDB was left running.)' 'Green'
exit 0
