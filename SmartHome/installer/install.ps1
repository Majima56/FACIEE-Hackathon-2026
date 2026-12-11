# Hearth-Berry: compile the Arduino Mega sensor program and upload it (Windows).
#
# What it does, all inside this bundle folder (nothing is installed system-wide):
#   1. downloads the official arduino-cli @@CLI_VERSION@@ and checks its SHA-256 against the
#      value written below (pinned from the official release checksum file);
#   2. installs the pinned Arduino AVR core and libraries into .arduino\ next to this file;
#   3. compiles SmartHome\ for the Arduino Mega 2560;
#   4. lists the serial (COM) ports, lets you choose the board and uploads after you confirm.
# Inputs: SmartHome\ (with Secrets.h), the USB-connected board, an internet connection.
# Options: -CompileOnly (no upload), -Port COM5 (skip the port menu), -Yes (no confirmation).
# Side effects: about 450 MB in .arduino\; uploading replaces the program on the board and
# resets it. Delete the whole folder to remove everything. Windows PowerShell 5.1 or newer.
param([switch]$CompileOnly, [string]$Port = '', [switch]$Yes)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $PSScriptRoot
$Tools = Join-Path $Root '.arduino'
$Cli = Join-Path $Tools 'bin\arduino-cli.exe'
$Sketch = Join-Path $Root 'SmartHome'
$Build = Join-Path $Tools 'build'
$Fqbn = 'arduino:avr:mega'
$CliVersion = '@@CLI_VERSION@@'
$AvrCore = '@@AVR_CORE@@'
$Libraries = @(@@PS_LIBRARIES@@)
$Checksums = @{
@@PS_CHECKSUMS@@
}
$env:ARDUINO_DIRECTORIES_DATA = Join-Path $Tools 'data'
$env:ARDUINO_DIRECTORIES_DOWNLOADS = Join-Path $Tools 'downloads'
$env:ARDUINO_DIRECTORIES_USER = Join-Path $Tools 'user'
$env:ARDUINO_UPDATER_ENABLE_NOTIFICATION = 'false'

function Step([string]$Text) { Write-Host ''; Write-Host "== $Text" -ForegroundColor Cyan }
function Fail([string]$Text) {
    Write-Host ''
    Write-Host "@@ERROR@@ $Text" -ForegroundColor Red
    exit 1
}
function Run-Cli([string]$FailText, [string[]]$Arguments) {
    & $Cli @Arguments
    if ($LASTEXITCODE -ne 0) { Fail $FailText }
}

Step '@@STEP_CHECK@@'
if ($Root -like '*\AppData\Local\Temp\*') { Fail '@@IN_ZIP@@' }
switch ($env:PROCESSOR_ARCHITECTURE) {
    'AMD64' { $Arch = '64bit' }
    'ARM64' { $Arch = 'ARM64' }
    'x86'   { $Arch = '32bit' }
    default { Fail "@@UNSUPPORTED_OS@@ ($($env:PROCESSOR_ARCHITECTURE))" }
}
if (-not (Test-Path (Join-Path $Sketch 'SmartHome.ino'))) { Fail '@@NO_SKETCH@@' }
if (-not (Test-Path (Join-Path $Sketch 'Secrets.h'))) { Fail '@@NO_SECRETS@@' }

$Asset = "arduino-cli_$($CliVersion)_Windows_$Arch.zip"
if (-not $Checksums.ContainsKey($Asset)) { Fail "@@UNSUPPORTED_OS@@ ($Asset)" }

if (-not (Test-Path $Cli)) {
    Step '@@STEP_DOWNLOAD@@'
    New-Item -ItemType Directory -Force -Path (Join-Path $Tools 'bin'), (Join-Path $Tools 'downloads') | Out-Null
    $Archive = Join-Path $Tools "downloads\$Asset"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    try {
        Invoke-WebRequest -UseBasicParsing -Uri "https://downloads.arduino.cc/arduino-cli/$Asset" -OutFile $Archive
    } catch { Fail '@@DOWNLOAD_FAILED@@' }
    $Actual = (Get-FileHash -Algorithm SHA256 -Path $Archive).Hash.ToLowerInvariant()
    if ($Actual -ne $Checksums[$Asset]) {
        Remove-Item -Force $Archive
        Fail '@@BAD_CHECKSUM@@'
    }
    $Unpack = Join-Path $Tools 'unpack'
    if (Test-Path $Unpack) { Remove-Item -Recurse -Force $Unpack }
    Expand-Archive -Path $Archive -DestinationPath $Unpack
    Move-Item -Force (Join-Path $Unpack 'arduino-cli.exe') $Cli
    Remove-Item -Recurse -Force $Unpack
}

Step '@@STEP_CORE@@'
Run-Cli '@@INDEX_FAILED@@' @('core', 'update-index')
Run-Cli '@@CORE_FAILED@@' @('core', 'install', "arduino:avr@$AvrCore")
Run-Cli '@@INDEX_FAILED@@' @('lib', 'update-index')
Run-Cli '@@CORE_FAILED@@' (@('lib', 'install', '--no-deps') + $Libraries)

Step '@@STEP_COMPILE@@'
New-Item -ItemType Directory -Force -Path $Build | Out-Null
Run-Cli '@@COMPILE_FAILED@@' @('compile', '--fqbn', $Fqbn, '--build-path', $Build, $Sketch)
Write-Host '@@COMPILE_OK@@' -ForegroundColor Green

if ($CompileOnly) {
    Write-Host ''
    Write-Host '@@DONE_COMPILE_ONLY@@' -ForegroundColor Green
    exit 0
}

Step '@@STEP_PORT@@'
if (-not $Port) {
    $Listing = & $Cli board list --json | Out-String
    if ($LASTEXITCODE -ne 0) { Fail '@@NO_PORTS@@' }
    $Parsed = $Listing | ConvertFrom-Json
    $Detected = @()
    if ($Parsed.detected_ports) { $Detected = @($Parsed.detected_ports) }
    $Ports = @($Detected | Where-Object { $_.port.protocol -eq 'serial' })
    if ($Ports.Count -eq 0) { Fail '@@NO_PORTS@@' }
    $Mega = @()
    for ($i = 0; $i -lt $Ports.Count; $i++) {
        $Entry = $Ports[$i]
        $Boards = @($Entry.matching_boards | Where-Object { $_ -ne $null })
        $Name = ($Boards | ForEach-Object { $_.name }) -join ', '
        if (-not $Name) { $Name = '@@UNKNOWN_BOARD@@' }
        if ($Boards | Where-Object { $_.fqbn -eq $Fqbn }) { $Mega += ($i + 1) }
        Write-Host ("  {0}) {1}  {2}  {3}" -f ($i + 1), $Entry.port.address, $Entry.port.protocol_label, $Name)
    }
    $Default = ''
    if ($Mega.Count -eq 1) { $Default = [string]$Mega[0] } elseif ($Ports.Count -eq 1) { $Default = '1' }
    if ($Default) { $Choice = Read-Host "@@CHOOSE_PORT@@ [$Default]" } else { $Choice = Read-Host '@@CHOOSE_PORT@@' }
    if (-not $Choice) { $Choice = $Default }
    $Number = 0
    if (-not [int]::TryParse($Choice, [ref]$Number) -or $Number -lt 1 -or $Number -gt $Ports.Count) { Fail '@@BAD_CHOICE@@' }
    $Port = $Ports[$Number - 1].port.address
}
Write-Host "@@PORT_CHOSEN@@ $Port"

if (-not $Yes) {
    Write-Host ''
    Write-Host '@@UPLOAD_WARNING@@' -ForegroundColor Yellow
    $Answer = Read-Host '@@CONFIRM@@ [y/N]'
    if (@('y', 'yes', 'd', 'da') -notcontains $Answer.Trim().ToLowerInvariant()) {
        Write-Host '@@CANCELLED@@'
        exit 0
    }
}

Step '@@STEP_UPLOAD@@'
Run-Cli '@@UPLOAD_FAILED@@' @('upload', '--fqbn', $Fqbn, '--input-dir', $Build, '-p', $Port, $Sketch)
Write-Host ''
Write-Host '@@DONE@@' -ForegroundColor Green
