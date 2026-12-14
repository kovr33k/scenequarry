param(
    [switch]$Check
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Invoke-Native {
    param(
        [string]$Label,
        [string]$File,
        [string[]]$Arguments
    )
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with code $LASTEXITCODE."
    }
}

$Root = Split-Path -Parent $PSScriptRoot
$Missing = $false
foreach ($Tool in @('python', 'ffmpeg', 'ffprobe', 'curl', 'node', 'npm', 'npx')) {
    if (-not (Get-Command $Tool -CommandType Application -ErrorAction SilentlyContinue)) {
        Write-Host "MISSING: $Tool"
        $Missing = $true
    }
}
if ($Missing) {
    throw 'Install the executables as described in docs/GUIDE.md and repeat.'
}

Invoke-Native -Label 'Python check' -File 'python' -Arguments @('-c', 'import sys; assert sys.version_info >= (3,11), ''Python 3.11+ required''')

$Filters = (& ffmpeg -hide_banner -filters 2>$null | Out-String)
if ($Filters -notmatch ' drawtext ') {
    Write-Host 'WARNING: FFmpeg without the drawtext filter (libfreetype): the contact sheet comes out without number and timecode in the cells. Install a build with freetype (gyan.dev or BtbN) and put it on PATH.'
}

$NodeVersion = (& node --version).Trim()
if ($LASTEXITCODE -ne 0) { throw 'Could not query the Node version.' }
$NodeMajor = [int](($NodeVersion -replace '^v', '').Split('.')[0])
if ($NodeMajor -lt 22) { throw "Node 22+ required (found $NodeVersion)." }

if ($Check) {
    Write-Host 'Installer prerequisites found; check does not install nor test network/login.'
    exit 0
}

Invoke-Native -Label 'venv creation' -File 'python' -Arguments @('-m', 'venv', (Join-Path $Root '.venv'))
$VenvPython = Join-Path $Root '.venv\Scripts\python.exe'
$PythonVersion = (& $VenvPython -c 'import sys; print(''%d.%d.%d'' % sys.version_info[:3])').Trim()
try {
    Invoke-Native -Label 'Python install' -File $VenvPython -Arguments @('-m', 'pip', 'install', '-r', (Join-Path $Root 'requirements.txt'))
} catch {
    Write-Host "Failed to install the Python dependencies: your Python is $PythonVersion; the pinned set was validated on Python 3.11-3.13."
    Write-Host 'Create the venv with an interpreter in that range or update requirements.txt as a reviewed set.'
    throw
}
Invoke-Native -Label 'yt-dlp/EJS/TikTok transport imports' -File $VenvPython -Arguments @('-c', 'import yt_dlp, yt_dlp_ejs, curl_cffi; print(''yt-dlp, EJS and TikTok transport imported'')')
$Tools = Join-Path $Root '.tools'
New-Item -ItemType Directory -Path $Tools -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $Root 'package.json'), (Join-Path $Root 'package-lock.json') -Destination $Tools -Force
Invoke-Native -Label 'Playwright CLI install' -File 'npm' -Arguments @('--cache', (Join-Path $Root '.tools\npm-cache'), 'ci', '--prefix', $Tools, '--ignore-scripts', '--no-audit', '--no-fund')
$Playwright = Join-Path $Root '.tools\node_modules\.bin\playwright-cli.cmd'
Invoke-Native -Label 'Playwright CLI check' -File $Playwright -Arguments @('--version')
$env:PATH = "$(Join-Path $Root '.venv\Scripts');$env:PATH"
Invoke-Native -Label 'Doctor' -File $VenvPython -Arguments @((Join-Path $Root 'scripts\gb.py'), 'doctor')

Write-Host "`nDependencies installed in .venv\ and .tools\; they are not part of the repository."
Write-Host 'Existing browser: follow docs/GUIDE.md to reuse the authorized session.'
