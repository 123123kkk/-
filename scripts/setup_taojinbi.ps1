param(
    [switch]$SkipTaskLaunch,
    [string]$TargetScript = "run_taojinbi.py",
    [string]$TaskLabel = "taojinbi task"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
if ($PSVersionTable.PSVersion.Major -ge 7) {
    $PSNativeCommandUseErrorActionPreference = $false
}

$Root = Split-Path -Parent $PSScriptRoot
$ToolsDir = Join-Path $Root ".tools"
$PlatformToolsDir = Join-Path $ToolsDir "platform-tools"
$LocalAdb = Join-Path $PlatformToolsDir "adb.exe"
$VenvDir = Join-Path $Root ".venv312"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$SetupMarker = Join-Path $VenvDir ".setup-complete"
$RequirementsFile = Join-Path $Root "requirements.txt"
$MainScript = Join-Path $Root $TargetScript
$SkipTaskLaunch = $SkipTaskLaunch -or ($env:TAOJINBI_SKIP_TASK -eq "1")
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUNBUFFERED = "1"

function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host "==== $Message ====" -ForegroundColor Cyan
}

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,
        [string[]]$Arguments = @(),
        [string]$FriendlyName = $FilePath
    )

    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$FriendlyName failed with exit code $LASTEXITCODE."
    }
}

function Find-Python312Path {
    $candidates = New-Object System.Collections.Generic.List[string]

    try {
        $launcherOutput = & py -0p 2>$null
        foreach ($line in $launcherOutput) {
            if ($line -match "3\.12" -and $line -match "([A-Za-z]:\\.*?python\.exe)") {
                $candidates.Add($Matches[1])
            }
        }
    } catch {
    }

    $knownPaths = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"),
        (Join-Path $env:LOCALAPPDATA "Python\Python312\python.exe"),
        (Join-Path $env:APPDATA "uv\python\cpython-3.12.12-windows-x86_64-none\python.exe")
    )

    foreach ($candidate in $knownPaths) {
        if (Test-Path $candidate) {
            $candidates.Add($candidate)
        }
    }

    foreach ($candidate in ($candidates | Select-Object -Unique)) {
        try {
            & $candidate --version *> $null
            return $candidate
        } catch {
        }
    }

    return $null
}

function Ensure-Python312 {
    $pythonPath = Find-Python312Path
    if ($pythonPath) {
        return $pythonPath
    }

    Write-Step "Installing Python 3.12"

    try {
        Invoke-Checked -FilePath "py" -Arguments @("install", "3.12") -FriendlyName "py install 3.12"
    } catch {
    }

    Start-Sleep -Seconds 2
    $pythonPath = Find-Python312Path
    if ($pythonPath) {
        return $pythonPath
    }

    try {
        Invoke-Checked -FilePath "winget" -Arguments @("install", "-e", "--id", "Python.Python.3.12", "--silent", "--accept-package-agreements", "--accept-source-agreements") -FriendlyName "winget install Python 3.12"
    } catch {
    }

    Start-Sleep -Seconds 2
    $pythonPath = Find-Python312Path
    if ($pythonPath) {
        return $pythonPath
    }

    throw "Python 3.12 was not found. Install Python 3.12 manually, then rerun this script."
}

function Ensure-Adb {
    $adbCommand = Get-Command adb -ErrorAction SilentlyContinue
    if ($adbCommand) {
        return $adbCommand.Source
    }

    if (Test-Path $LocalAdb) {
        return $LocalAdb
    }

    Write-Step "Downloading Android platform-tools"

    New-Item -ItemType Directory -Force -Path $ToolsDir | Out-Null
    $zipPath = Join-Path $ToolsDir "platform-tools-latest-windows.zip"
    Invoke-WebRequest -Uri "https://dl.google.com/android/repository/platform-tools-latest-windows.zip" -OutFile $zipPath

    if (Test-Path $PlatformToolsDir) {
        Remove-Item $PlatformToolsDir -Recurse -Force
    }

    Expand-Archive -Path $zipPath -DestinationPath $ToolsDir -Force
    Remove-Item $zipPath -Force

    if (!(Test-Path $LocalAdb)) {
        throw "adb.exe download failed."
    }

    return $LocalAdb
}

function Ensure-Venv {
    param([string]$PythonExe)

    if (!(Test-Path $VenvPython)) {
        Write-Step "Creating virtual environment"
        Invoke-Checked -FilePath $PythonExe -Arguments @("-m", "venv", $VenvDir) -FriendlyName "python -m venv"
    }

    return $VenvPython
}

function Install-Requirements {
    param([string]$PythonExe)

    Write-Step "Upgrading pip, setuptools, wheel"
    Invoke-Checked -FilePath $PythonExe -Arguments @("-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel") -FriendlyName "pip upgrade"

    Write-Step "Installing PyTorch CPU wheels"
    Invoke-Checked -FilePath $PythonExe -Arguments @("-m", "pip", "install", "--upgrade", "torch", "torchvision", "--index-url", "https://download.pytorch.org/whl/cpu") -FriendlyName "pip install torch torchvision"

    Write-Step "Installing project requirements"
    Invoke-Checked -FilePath $PythonExe -Arguments @("-m", "pip", "install", "-r", $RequirementsFile) -FriendlyName "pip install requirements"
}

function Get-DeviceState {
    param([string]$AdbExe)

    Invoke-Checked -FilePath $AdbExe -Arguments @("start-server") -FriendlyName "adb start-server"

    $devices = @()
    $unauthorized = @()
    $offline = @()

    foreach ($line in (& $AdbExe devices)) {
        if ($line -match "^(?<serial>\S+)\s+device$") {
            $devices += $Matches.serial
            continue
        }

        if ($line -match "^(?<serial>\S+)\s+unauthorized$") {
            $unauthorized += $Matches.serial
            continue
        }

        if ($line -match "^(?<serial>\S+)\s+offline$") {
            $offline += $Matches.serial
            continue
        }
    }

    return [pscustomobject]@{
        Devices      = $devices
        Unauthorized = $unauthorized
        Offline      = $offline
    }
}

function Initialize-Devices {
    param(
        [string]$PythonExe,
        [object]$State
    )

    if ($State.Devices.Count -eq 0) {
        return
    }

    Write-Step "Initializing uiautomator2 on connected device(s)"

    foreach ($serial in $State.Devices) {
        Write-Host "Initializing $serial ..."
        Invoke-Checked -FilePath $PythonExe -Arguments @("-m", "uiautomator2", "init", "--serial", $serial) -FriendlyName "uiautomator2 init $serial"
    }
}

$pythonExe = Ensure-Python312
Write-Step "Using Python 3.12"
Write-Host $pythonExe

$adbExe = Ensure-Adb
$env:Path = "$(Split-Path -Parent $adbExe);$env:Path"
Write-Step "Using adb"
Write-Host $adbExe

$venvPythonExe = Ensure-Venv -PythonExe $pythonExe

if (!(Test-Path $MainScript)) {
    throw "Target script not found: $MainScript"
}

if (!(Test-Path $SetupMarker)) {
    Install-Requirements -PythonExe $venvPythonExe

    Invoke-Checked -FilePath $venvPythonExe -Arguments @("-c", "import uiautomator2, easyocr, ddddocr, cv2, torch; print('imports-ok')") -FriendlyName "dependency import check"
    Set-Content -Path $SetupMarker -Value (Get-Date -Format "s")
}

$deviceState = Get-DeviceState -AdbExe $adbExe

if ($deviceState.Unauthorized.Count -gt 0) {
    Write-Step "Phone detected but USB debugging is not authorized"
    Write-Host "Unauthorized device(s): $($deviceState.Unauthorized -join ', ')"
    Write-Host "Unlock the phone, allow the USB debugging prompt, then rerun the BAT."
    exit 0
}

if ($deviceState.Offline.Count -gt 0) {
    Write-Step "Phone detected but adb reports it as offline"
    Write-Host "Offline device(s): $($deviceState.Offline -join ', ')"
    Write-Host "Reconnect the USB cable, then rerun the BAT."
    exit 0
}

if ($deviceState.Devices.Count -eq 0) {
    Write-Step "Environment is ready"
    Write-Host "No Android device is connected yet."
    Write-Host "Next time:"
    Write-Host "1. Connect the phone with a USB cable."
    Write-Host "2. Enable USB debugging and confirm the RSA prompt."
    Write-Host "3. Double-click the BAT again to start the task."
    exit 0
}

Initialize-Devices -PythonExe $venvPythonExe -State $deviceState

if ($SkipTaskLaunch) {
    Write-Step "Environment and device initialization completed"
    Write-Host "Task launch was skipped because TAOJINBI_SKIP_TASK=1."
    exit 0
}

Push-Location $Root
try {
    Write-Step "Starting $TaskLabel"
    Invoke-Checked -FilePath $venvPythonExe -Arguments @($MainScript) -FriendlyName $TaskLabel
} finally {
    Pop-Location
}
