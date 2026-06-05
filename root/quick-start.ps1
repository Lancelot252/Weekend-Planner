[CmdletBinding()]
param(
    [int]$ApiPort = 3000,
    [int]$FrontendPort = 5173,
    [switch]$NoInstall,
    [switch]$SkipPythonDeps,
    [switch]$NoBrowser,
    [switch]$CheckOnly
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$ServerDir = Join-Path $Root "server"
$FrontendDir = Join-Path $Root "frontend"
$CacheDir = Join-Path (Join-Path $Root "memory") "npm-cache"
$ConfigPath = Join-Path $Root "config.json"
$LocalConfigPath = Join-Path $Root "quick-start.local.ps1"
$DefaultNpmCandidates = @(
    "E:\Apps\nodejs\npm.cmd"
)
$DefaultNodeCandidates = @(
    "E:\Apps\nodejs\node.exe"
)
$DefaultPythonCandidates = @(
    "E:\Apps\Python311\python.exe",
    "C:\Python311\python.exe"
)
$LocalToolConfig = @{}
$NodeCommand = $null
$NpmCommand = $null
$PythonCommand = $null
$ApiPortBusy = $false
$FrontendPortBusy = $false
$ApiCommand = $null
$FrontendCommand = $null

function Write-Section($Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Assert-Command($Name, $InstallHint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Missing command '$Name'. $InstallHint"
    }
}

function Resolve-CommandPath($Name, $InstallHint, [string[]]$Candidates = @()) {
    # Check local candidates FIRST so quick-start.local.ps1 always takes priority over PATH
    foreach ($candidate in $Candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            $resolved = (Resolve-Path -LiteralPath $candidate).Path
            Write-Host "  Using $Name from local config: $resolved"
            return $resolved
        }
    }

    # Fall back to PATH lookup
    $command = Get-Command $Name -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command) {
        return $command.Source
    }

    throw "Missing command '$Name'. $InstallHint"
}

function Get-LocalToolConfig {
    if (-not (Test-Path -LiteralPath $LocalConfigPath)) {
        return @{}
    }

    $config = & $LocalConfigPath
    if ($null -eq $config) {
        return @{}
    }
    if ($config -isnot [hashtable]) {
        throw "quick-start.local.ps1 must return a hashtable."
    }
    return $config
}

function Get-ToolCandidates([string]$Key, [string[]]$Defaults) {
    $localCandidates = @()
    if ($script:LocalToolConfig.ContainsKey($Key)) {
        $localValue = $script:LocalToolConfig[$Key]
        if ($null -ne $localValue) {
            $localCandidates = @($localValue)
        }
    }

    return @($localCandidates + $Defaults)
}

function Quote-PS($Value) {
    return "'" + $Value.Replace("'", "''") + "'"
}

function Resolve-NodeForNpm($NpmPath) {
    $npmDir = Split-Path -Parent $NpmPath
    $localNode = Join-Path $npmDir "node.exe"
    if (Test-Path -LiteralPath $localNode) {
        return (Resolve-Path -LiteralPath $localNode).Path
    }

    return Resolve-CommandPath "node" "Install Node.js 20 LTS or newer." (Get-ToolCandidates "NodeCandidates" $DefaultNodeCandidates)
}

function Assert-PortFree($Port, $Label) {
    $connection = Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue
    if ($connection) {
        $owners = $connection | Select-Object -ExpandProperty OwningProcess -Unique
        $ownerInfo = $owners | ForEach-Object {
            $process = Get-Process -Id $_ -ErrorAction SilentlyContinue
            if ($process) { "$($process.ProcessName) PID=$_" } else { "PID=$_" }
        }
        throw "$Label port $Port is already in use by $($ownerInfo -join ', '). Stop the existing process or rerun with a different port, for example: .\quick-start.ps1 -ApiPort 3001 -FrontendPort 5174"
    }
}

function Test-PortBusy($Port) {
    return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

function Get-PortOwnerText($Port) {
    $connection = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if (-not $connection) {
        return ""
    }
    $owners = $connection | Select-Object -ExpandProperty OwningProcess -Unique
    $ownerInfo = $owners | ForEach-Object {
        $process = Get-Process -Id $_ -ErrorAction SilentlyContinue
        if ($process) { "$($process.ProcessName) PID=$_" } else { "PID=$_" }
    }
    return ($ownerInfo -join ", ")
}

function Test-HttpReady($Url) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 3
        return [bool]($response.StatusCode -ge 200 -and $response.StatusCode -lt 500)
    } catch {
        return $false
    }
}

function Wait-HttpReady($Url, $Label, [int]$TimeoutSeconds = 45) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-HttpReady $Url) {
            Write-Host "$Label ready: $Url"
            return
        }
        Start-Sleep -Milliseconds 700
    }

    throw "$Label did not become reachable at $Url within $TimeoutSeconds seconds. Check the opened service window for startup errors."
}

function Ensure-NodeDeps($Directory, $Label) {
    $nodeModules = Join-Path $Directory "node_modules"
    if ((Test-Path $nodeModules) -or $NoInstall) {
        Write-Host "$Label dependencies: OK"
        return
    }

    Write-Section "Installing $Label dependencies"
    New-Item -ItemType Directory -Force -Path $CacheDir | Out-Null
    Push-Location $Directory
    try {
        & $script:NpmCommand install --cache $CacheDir
    } finally {
        Pop-Location
    }
}

function Ensure-PythonDeps {
    if ($SkipPythonDeps -or $NoInstall) {
        Write-Host "Python dependency check: skipped"
        return
    }

    & $script:PythonCommand -c "import pydantic, httpx" 2>$null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "Python dependencies: OK"
        return
    }

    Write-Section "Installing Python dependencies"
    Push-Location $Root
    try {
        & $script:PythonCommand -m pip install -r requirements.txt
    } finally {
        Pop-Location
    }
}

function Assert-LlmConfig {
    if (-not (Test-Path $ConfigPath)) {
        throw "Missing config.json. Copy config.example.json to config.json and fill llm.api_key before starting demo AI mode."
    }
    $config = Get-Content -Raw -Path $ConfigPath | ConvertFrom-Json
    if (-not $config.llm.api_key -or $config.llm.api_key -eq "YOUR_API_KEY_HERE") {
        throw "LLM is not configured. Fill llm.api_key in config.json; demo mode has no rule/mock plan fallback."
    }
}

function Start-Terminal($Title, $Directory, $Command) {
    $script = @"
`$Host.UI.RawUI.WindowTitle = '$Title'
Set-Location -LiteralPath '$Directory'
$Command
"@
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($script))
    Start-Process powershell.exe -ArgumentList @(
        "-NoProfile",
        "-NoExit",
        "-ExecutionPolicy",
        "Bypass",
        "-EncodedCommand",
        $encoded
    ) | Out-Null
}

Write-Section "Checking tools"
$script:LocalToolConfig = Get-LocalToolConfig
$npmCandidates = Get-ToolCandidates "NpmCandidates" $DefaultNpmCandidates
try {
    $script:NpmCommand = Resolve-CommandPath "npm.cmd" "" $npmCandidates
} catch {
    try {
        $script:NpmCommand = Resolve-CommandPath "npm" "" $npmCandidates
    } catch {
        throw "Missing npm. Install Node.js 20 LTS or newer, or configure quick-start.local.ps1 for this machine."
    }
}
$script:NodeCommand = Resolve-NodeForNpm $script:NpmCommand
$pythonCandidates = Get-ToolCandidates "PythonCandidates" $DefaultPythonCandidates
function Test-RealPython($Path) {
    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return $false }
    # Reject Windows Store stub (AppX / WindowsApps)
    if ($Path -like "*\WindowsApps\*") {
        Write-Host "  Skipping Windows Store stub: $Path"
        return $false
    }
    # Verify it actually runs
    $version = & $Path --version 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  $Path failed to run (exit code $LASTEXITCODE): $version"
        return $false
    }
    return $true
}

$script:PythonCommand = $null
# First, try local candidates explicitly
foreach ($candidate in $pythonCandidates) {
    if ($candidate -and (Test-Path -LiteralPath $candidate) -and (Test-RealPython $candidate)) {
        $script:PythonCommand = (Resolve-Path -LiteralPath $candidate).Path
        Write-Host "  Using Python from local config: $script:PythonCommand"
        break
    }
}
# Then try PATH commands in order: python3, python, py
if (-not $script:PythonCommand) {
    foreach ($name in @("python3", "python", "py")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($cmd -and (Test-RealPython $cmd.Source)) {
            $script:PythonCommand = $cmd.Source
            break
        }
    }
}
if (-not $script:PythonCommand) {
    throw "Missing Python 3.11+. Install Python and add it to PATH, or configure PythonCandidates in quick-start.local.ps1."
}
Write-Host "Node:   $script:NodeCommand"
Write-Host "npm:    $script:NpmCommand"
Write-Host "Python: $script:PythonCommand"

Write-Section "Checking ports"
$script:ApiPortBusy = Test-PortBusy $ApiPort
$script:FrontendPortBusy = Test-PortBusy $FrontendPort
if ($script:ApiPortBusy) {
    Write-Host "API port $ApiPort is already in use by $(Get-PortOwnerText $ApiPort); the script will reuse it."
} else {
    Write-Host "API port $ApiPort is available."
}
if ($script:FrontendPortBusy) {
    Write-Host "Frontend port $FrontendPort is already in use by $(Get-PortOwnerText $FrontendPort); the script will reuse it."
} else {
    Write-Host "Frontend port $FrontendPort is available."
}

Write-Section "Checking LLM config"
Assert-LlmConfig
Write-Host "LLM config: OK"

Write-Section "Checking dependencies"
Ensure-PythonDeps
Ensure-NodeDeps $ServerDir "server"
Ensure-NodeDeps $FrontendDir "frontend"

$apiUrl = "http://127.0.0.1:$ApiPort"
$frontendUrl = "http://127.0.0.1:$FrontendPort"
$browserUrl = $apiUrl
$apiHealthUrl = "$apiUrl/api/demo-mock/summary"
$frontendHealthUrl = $frontendUrl
$nodemonScript = Join-Path (Join-Path (Join-Path (Join-Path $ServerDir 'node_modules') 'nodemon') 'bin') 'nodemon.js'
$viteScript = Join-Path (Join-Path (Join-Path (Join-Path $FrontendDir 'node_modules') 'vite') 'bin') 'vite.js'

$pythonPath = Quote-PS $script:PythonCommand
if (Test-Path -LiteralPath $nodemonScript) {
    $script:ApiCommand = "`$env:PORT='$ApiPort'; `$env:FRONTEND_DEV_URL='$frontendUrl'; `$env:PYTHON=$pythonPath; & $(Quote-PS $script:NodeCommand) $(Quote-PS $nodemonScript) index.js"
} else {
    $script:ApiCommand = "`$env:PORT='$ApiPort'; `$env:FRONTEND_DEV_URL='$frontendUrl'; `$env:PYTHON=$pythonPath; & $(Quote-PS $script:NodeCommand) index.js"
}

if (-not (Test-Path -LiteralPath $viteScript)) {
    throw "Missing Vite entry script at $viteScript. Run without -NoInstall or run npm install in frontend/."
}
$script:FrontendCommand = "`$env:VITE_USE_REAL_API='true'; `$env:VITE_API_BASE='$apiUrl/api'; & $(Quote-PS $script:NodeCommand) $(Quote-PS $viteScript) --host 127.0.0.1 --port $FrontendPort"

if ($CheckOnly) {
    Write-Section "Check complete"
    Write-Host "API command:       cd server; $script:ApiCommand"
    Write-Host "Frontend command:  cd frontend; $script:FrontendCommand"
    Write-Host "Browser URL:       $browserUrl"
    Write-Host "Vite URL:          $frontendUrl"
    exit 0
}

Write-Section "Starting services"
if ($script:ApiPortBusy) {
    Write-Host "Skipping API start because port $ApiPort is already listening."
} else {
    Start-Terminal "Weekend Agent API" $ServerDir $script:ApiCommand
}
if ($script:FrontendPortBusy) {
    Write-Host "Skipping frontend start because port $FrontendPort is already listening."
} else {
    Start-Terminal "Weekend Agent Frontend" $FrontendDir $script:FrontendCommand
}

Write-Section "Waiting for services"
Wait-HttpReady $apiHealthUrl "API"
Wait-HttpReady $frontendHealthUrl "Frontend"

Write-Section "Ready"
Write-Host "API:      $apiUrl"
Write-Host "Browser:  $browserUrl"
Write-Host "Vite:     $frontendUrl"
Write-Host "PowerShell windows were opened only for services that were not already running."

if (-not $NoBrowser) {
    Start-Process $browserUrl
}
