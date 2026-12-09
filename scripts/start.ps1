<#
.SYNOPSIS
    Start TripPilot (API on :8080, web UI on :5173) with one command.

.DESCRIPTION
    1. checks the MongoDB service is running (and tells you the exact elevated
       command to start it if it is not);
    2. checks the Python virtualenv, the .env file and the frontend packages;
    3. bootstraps the database (scripts/init_db.py, idempotent, quiet);
    4. starts uvicorn (127.0.0.1:8080, --reload) and `npm run dev` (127.0.0.1:5173)
       as background processes, logging to logs\api.log and logs\web.log and
       recording their PIDs in logs\api.pid and logs\web.pid;
    5. waits until /health answers, then prints the URLs and the demo login.

    Stop everything again with:  .\scripts\stop.ps1

.PARAMETER ApiPort
    Port for the API. Default 8080. (The Vite dev proxy is pointed at it.)

.PARAMETER UiPort
    Port for the web UI. Default 5173.

.PARAMETER StartupTimeoutSeconds
    How long to wait for each server to answer. Default 90.

.PARAMETER NoUi
    Start only the API.

.PARAMETER SkipDbInit
    Do not run scripts/init_db.py first.

.EXAMPLE
    .\scripts\start.ps1
#>
[CmdletBinding()]
param(
    [int]$ApiPort = 8080,
    [int]$UiPort = 5173,
    [int]$StartupTimeoutSeconds = 90,
    [switch]$NoUi,
    [switch]$SkipDbInit
)

$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$LogDir = Join-Path $Root 'logs'
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Frontend = Join-Path $Root 'frontend'
$EnvFile = Join-Path $Root '.env'
$ApiUrl = "http://127.0.0.1:$ApiPort"
$UiUrl = "http://127.0.0.1:$UiPort"

function Write-Step([string]$Text) { Write-Host "==> $Text" -ForegroundColor Cyan }
function Write-Ok([string]$Text) { Write-Host "    ok: $Text" -ForegroundColor Green }
function Write-Warn([string]$Text) { Write-Host "    warning: $Text" -ForegroundColor Yellow }

function Stop-Everything {
    # Used on a failed start so nothing is left half-running.
    try { & (Join-Path $PSScriptRoot 'stop.ps1') -ApiPort $ApiPort -UiPort $UiPort -Quiet } catch { }
}

function Fail([string]$Message, [string]$Hint = '') {
    Write-Host ''
    Write-Host "ERROR: $Message" -ForegroundColor Red
    if ($Hint) { Write-Host $Hint }
    exit 1
}

function Get-DotEnvValue([string]$Name) {
    # Reads one value from .env. Values are never printed by this script.
    if (-not (Test-Path -LiteralPath $EnvFile)) { return '' }
    foreach ($line in Get-Content -LiteralPath $EnvFile) {
        if ($line -match "^\s*$Name\s*=\s*(.*)$") {
            $value = $Matches[1].Trim()
            $quoted = ($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'"))
            if ($value.Length -ge 2 -and $quoted) {
                $value = $value.Substring(1, $value.Length - 2)
            }
            return $value
        }
    }
    return ''
}

function Test-TcpPort([string]$Address, [int]$Port, [int]$TimeoutMs = 1500) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $pending = $client.BeginConnect($Address, $Port, $null, $null)
        if (-not $pending.AsyncWaitHandle.WaitOne($TimeoutMs)) { return $false }
        $client.EndConnect($pending)
        return $true
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Get-PortOwner([int]$Port) {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $conn) { return $null }
    return Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
}

function Get-Tracked([string]$Name) {
    # The process recorded in logs\<name>.pid, if it is still the same process.
    $file = Join-Path $LogDir "$Name.pid"
    if (-not (Test-Path -LiteralPath $file)) { return $null }
    $lines = @(Get-Content -LiteralPath $file)
    if ($lines.Count -lt 2) { Remove-Item -LiteralPath $file -Force; return $null }
    $proc = Get-Process -Id ([int]$lines[0]) -ErrorAction SilentlyContinue
    if (-not $proc) { Remove-Item -LiteralPath $file -Force; return $null }
    try {
        $same = ($proc.StartTime.ToUniversalTime().ToString('o') -eq $lines[1])
    } catch { $same = $false }
    if (-not $same) { Remove-Item -LiteralPath $file -Force; return $null }
    return $proc
}

function Wait-Http([string]$Url, [string]$Name, [string]$TrackedName) {
    $deadline = (Get-Date).AddSeconds($StartupTimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (-not (Get-Tracked $TrackedName)) {
            $log = Join-Path $LogDir "$TrackedName.log"
            Write-Host ''
            Write-Host "The $Name process exited during startup. Last lines of ${log}:" -ForegroundColor Red
            if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Tail 25 }
            Stop-Everything
            exit 1
        }
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($response.StatusCode -eq 200) { return $response }
        } catch { }
        Start-Sleep -Milliseconds 700
    }
    Write-Host ''
    Write-Host "$Name did not answer on $Url within $StartupTimeoutSeconds s. Last log lines:" -ForegroundColor Red
    $log = Join-Path $LogDir "$TrackedName.log"
    if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Tail 25 }
    Stop-Everything
    exit 1
}

function Start-Background([string]$Name, [string]$CommandLine, [string]$WorkDir) {
    # cmd.exe wraps the command so stdout and stderr land in ONE log file. The
    # tracked PID is the cmd.exe; stop.ps1 kills it together with its children.
    $log = Join-Path $LogDir "$Name.log"
    $argLine = '/d /s /c "' + $CommandLine + ' > "' + $log + '" 2>&1"'
    $proc = Start-Process -FilePath $env:ComSpec -ArgumentList $argLine -WorkingDirectory $WorkDir -WindowStyle Hidden -PassThru
    Start-Sleep -Milliseconds 400
    $started = $proc.StartTime.ToUniversalTime().ToString('o')
    Set-Content -LiteralPath (Join-Path $LogDir "$Name.pid") -Value @("$($proc.Id)", $started) -Encoding ASCII
    return $proc
}

# --- 1. MongoDB ------------------------------------------------------------------------

Write-Step 'Checking MongoDB'
$mongoUrl = Get-DotEnvValue 'MONGODB_URL'
if (-not $mongoUrl) { $mongoUrl = 'mongodb://localhost:27017' }
$mongoLocal = $mongoUrl -match '^mongodb://(?:[^@/]*@)?(localhost|127\.0\.0\.1)(:\d+)?(/|\?|$)'
if (-not $mongoLocal) {
    Write-Ok 'MONGODB_URL is not local; skipping the service check (init_db will test the connection)'
} else {
    $mongoPort = 27017
    if ($mongoUrl -match '^mongodb://(?:[^@/]*@)?(?:localhost|127\.0\.0\.1):(\d+)') { $mongoPort = [int]$Matches[1] }
    $service = Get-Service -Name 'MongoDB*' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($service -and $service.Status -ne 'Running') {
        Write-Warn "service '$($service.Name)' is $($service.Status); trying to start it"
        try {
            Start-Service -Name $service.Name -ErrorAction Stop
        } catch {
            Fail "The MongoDB service '$($service.Name)' is not running and could not be started without administrator rights." (
                "Start it from an ELEVATED PowerShell (or paste this into any PowerShell, which asks for elevation):`n`n" +
                "    Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile','-Command','Start-Service -Name $($service.Name)'`n`n" +
                'then run .\scripts\start.ps1 again.')
        }
    }
    $deadline = (Get-Date).AddSeconds(20)
    while (-not (Test-TcpPort '127.0.0.1' $mongoPort) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
    if (-not (Test-TcpPort '127.0.0.1' $mongoPort)) {
        if ($service) {
            Fail "MongoDB service '$($service.Name)' is running but nothing answers on port $mongoPort." 'Check the MongoDB log in its data directory.'
        }
        Fail "No MongoDB found: there is no MongoDB service and nothing is listening on port $mongoPort." (
            "Install MongoDB Community Server (https://www.mongodb.com/try/download/community, choose 'Install as a service'),`n" +
            'or start your own mongod, then run .\scripts\start.ps1 again. See docs\SETUP.md.')
    }
    if ($service) { Write-Ok "service '$($service.Name)' is running and port $mongoPort answers" }
    else { Write-Ok "mongod is listening on port $mongoPort (no Windows service found)" }
}

# --- 2. Python, .env, frontend packages ---------------------------------------------------

Write-Step 'Checking the Python environment and .env'
if (-not (Test-Path -LiteralPath $Python)) {
    Fail "Virtualenv not found at .venv\Scripts\python.exe." (
        "Create it with:`n`n    python -m venv .venv`n    .\.venv\Scripts\python.exe -m pip install -r requirements.txt`n")
}
Write-Ok "$(& $Python --version)"

if (-not (Test-Path -LiteralPath $EnvFile)) {
    Fail '.env not found.' (
        "Create it from the template, then fill in GROQ_API_KEY and JWT_SECRET:`n`n    Copy-Item .env.example .env`n`n" +
        'JWT_SECRET: .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"')
}
if (-not (Get-DotEnvValue 'GROQ_API_KEY')) {
    Fail 'GROQ_API_KEY is empty in .env.' 'Create a free key at https://console.groq.com/keys (see docs\API_KEYS.md).'
}
if ((Get-DotEnvValue 'JWT_SECRET').Length -lt 32) {
    Fail 'JWT_SECRET in .env is missing or shorter than 32 characters.' 'Generate one: .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"'
}
Write-Ok '.env present, GROQ_API_KEY and JWT_SECRET set'
$optional = @{ SERPAPI_API_KEY = 'real flight prices'; DUFFEL_API_TOKEN = 'flight booking'; LITEAPI_API_KEY = 'hotels and hotel booking'; GEOAPIFY_API_KEY = 'restaurants and sights' }
foreach ($key in ($optional.Keys | Sort-Object)) {
    if (-not (Get-DotEnvValue $key)) { Write-Warn "$key is empty: $($optional[$key]) will be skipped (docs\API_KEYS.md)" }
}

if (-not $NoUi) {
    Write-Step 'Checking the frontend'
    if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
        Fail 'npm was not found on PATH.' 'Install Node.js 20 or newer from https://nodejs.org, or run with -NoUi for the API only.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $Frontend 'node_modules'))) {
        Write-Warn 'frontend\node_modules is missing; running npm ci (first run only)'
        Push-Location -LiteralPath $Frontend
        try {
            & npm.cmd ci --no-audit --no-fund
            if ($LASTEXITCODE -ne 0) { Fail 'npm ci failed.' 'Fix the error above, or run: cd frontend; npm install' }
        } finally { Pop-Location }
    }
    Write-Ok 'frontend packages installed'
}

# --- 3. already running? ports free? -----------------------------------------------------

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

$apiTracked = Get-Tracked 'api'
$webTracked = Get-Tracked 'web'
if ($apiTracked -and ($NoUi -or $webTracked)) {
    Write-Host ''
    Write-Host 'TripPilot is already running (started by this script).' -ForegroundColor Green
    Write-Host "  UI : $UiUrl"
    Write-Host "  API: $ApiUrl   (docs: $ApiUrl/docs)"
    Write-Host '  Stop with .\scripts\stop.ps1'
    exit 0
}
if ($apiTracked -or $webTracked) {
    Write-Warn 'only part of a previous run is alive; stopping it first'
    Stop-Everything
}
$ports = @($ApiPort)
if (-not $NoUi) { $ports += $UiPort }
foreach ($port in $ports) {
    $owner = Get-PortOwner $port
    if ($owner) {
        Fail "Port $port is already in use by $($owner.ProcessName) (PID $($owner.Id)), which this script did not start." (
            "Stop that program, or use another port:  .\scripts\start.ps1 -ApiPort 8010 -UiPort 5180")
    }
}

# --- 4. database -----------------------------------------------------------------------------

if (-not $SkipDbInit) {
    Write-Step 'Bootstrapping the database'
    $initOut = Join-Path $LogDir 'init_db.log'
    $init = Start-Process -FilePath $Python -ArgumentList @('-m', 'scripts.init_db', '--quiet') -WorkingDirectory $Root `
        -NoNewWindow -Wait -PassThru -RedirectStandardOutput $initOut -RedirectStandardError (Join-Path $LogDir 'init_db.err.log')
    if ($init.ExitCode -ne 0) {
        Get-Content -LiteralPath $initOut, (Join-Path $LogDir 'init_db.err.log') -ErrorAction SilentlyContinue
        Fail "scripts.init_db failed (exit code $($init.ExitCode))." 'Is MongoDB reachable and is .env correct? Run it directly for detail: .\.venv\Scripts\python.exe -m scripts.init_db'
    }
    Write-Ok ((Get-Content -LiteralPath $initOut | Select-Object -Last 1))
}

# --- 5. start the servers ----------------------------------------------------------------------

$env:PYTHONUNBUFFERED = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:NO_COLOR = '1'
$env:VITE_API_TARGET = $ApiUrl

Write-Step "Starting the API on $ApiUrl"
$apiCmd = '"' + $Python + '" -m uvicorn agentflow.api.main:app --host 127.0.0.1 --port ' + $ApiPort + ' --reload --reload-dir agentflow'
$null = Start-Background 'api' $apiCmd $Root
$null = Wait-Http "$ApiUrl/health" 'API' 'api'
Write-Ok "/health answers at $ApiUrl/health"

try {
    $ready = (Invoke-WebRequest -Uri "$ApiUrl/health/ready" -UseBasicParsing -TimeoutSec 5).Content | ConvertFrom-Json
    $configured = @($ready.providers.PSObject.Properties | Where-Object { $_.Value } | ForEach-Object { $_.Name }) -join ', '
    Write-Ok "/health/ready: status=$($ready.status), mongodb=$($ready.mongodb), sandbox_only=$($ready.sandbox_only), review_before_booking=$($ready.review_before_booking), auto_book=$($ready.auto_book)"
    Write-Ok "providers configured: $configured"
} catch {
    Write-Warn "/health/ready could not be read: $($_.Exception.Message)"
}

if (-not $NoUi) {
    Write-Step "Starting the web UI on $UiUrl"
    $webCmd = 'npm.cmd run dev -- --host 127.0.0.1 --port ' + $UiPort + ' --strictPort'
    $null = Start-Background 'web' $webCmd $Frontend
    $null = Wait-Http "$UiUrl/" 'web UI' 'web'
    Write-Ok "the UI answers at $UiUrl"
}

# --- 6. done ---------------------------------------------------------------------------------------

Write-Host ''
Write-Host 'TripPilot is running.' -ForegroundColor Green
if (-not $NoUi) { Write-Host "  UI      : $UiUrl" }
Write-Host "  API     : $ApiUrl   (interactive docs: $ApiUrl/docs)"
Write-Host "  Logs    : $LogDir\api.log" -NoNewline
if (-not $NoUi) { Write-Host " and web.log" } else { Write-Host '' }
Write-Host ''
Write-Host '  Demo login (created by init_db):'
Write-Host '      demo@trippilot.app  /  AgentFlowDemo2026'
Write-Host '      admin@trippilot.app /  AgentFlowAdmin2026   (admin)'
Write-Host ''
Write-Host '  Bookings are SANDBOX-only unless you change TRAVEL_SANDBOX_ONLY and your keys.'
Write-Host '  Stop with:  .\scripts\stop.ps1'
