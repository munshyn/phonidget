# Sets up Phonidget on this PC and on the phone. Double-click setup.cmd to run it.
# Safe to run again: it skips what is already there, and that is also how to update the phone app.

$Release = 'https://github.com/munshyn/phonidget/releases/latest/download/Phonidget.apk'
$Package = 'com.phonidget'
$script:Later = @()     # what the user still has to do, shown at the end

function Write-Step($text) { Write-Host "`n$text" -ForegroundColor Cyan }
function Write-Good($text) { Write-Host "  $text" -ForegroundColor Green }
function Write-Note($text) { Write-Host "  $text" -ForegroundColor Yellow }
function Add-Later($text) { $script:Later += $text; Write-Note $text }

function Read-Yes($question) { (Read-Host "  $question (Y/n)") -notmatch '^\s*n' }

# Programs installed a moment ago are only on the PATH of new windows, so read it again.
function Update-Path {
    $env:PATH = ('Machine', 'User' | ForEach-Object { [Environment]::GetEnvironmentVariable('PATH', $_) }) -join ';'
}

function Test-Python {
    # Without Python, Windows has a stand-in "python" that only opens the Store. It fails this check.
    try { & python -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>$null | Out-Null; $LASTEXITCODE -eq 0 } catch { $false }
}

function Find-Adb {
    $sdk = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
    if (Test-Path $sdk) { return $sdk }
    $found = Get-Command adb -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { $found.Source }
}

function Test-Obs { Test-Path 'HKLM:\SOFTWARE\Classes\CLSID\{A3FCE0F5-3493-419F-958A-ABA1250EC20B}' }

function Test-Cable { [bool](Get-CimInstance Win32_SoundDevice | Where-Object { $_.Name -like '*VB-Audio Virtual Cable*' }) }

function Install-Program($id, $name, $page) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Write-Note "Windows' installer (winget) is missing on this PC. Get $name from $page"
        return
    }
    Write-Host "  Installing $name. Windows may ask for permission."
    Start-Process winget "install --id $id --exact --source winget" -NoNewWindow -Wait
    Update-Path
}

# Returns $true when it is there in the end.
function Set-Need($test, $id, $name, $page) {
    if (& $test) { Write-Good "$name is already installed."; return $true }
    Install-Program $id $name $page
    if (& $test) { Write-Good "$name is installed."; return $true }
    $false
}

function Get-Phones($adb) {
    foreach ($line in (& $adb devices 2>$null | Select-Object -Skip 1)) {
        if ($line -match '^(\S+)\t(\S+)') { [pscustomobject]@{ Serial = $Matches[1]; State = $Matches[2] } }
    }
}

# Waits until exactly one phone is ready. Returns its serial number, or nothing if the user skips.
function Wait-Phone($adb) {
    $told = $false
    while ($true) {
        $phones = @(Get-Phones $adb)
        $ready = @($phones | Where-Object { $_.State -eq 'device' })
        if ($ready.Count -eq 1) { return $ready[0].Serial }
        if ($ready.Count -gt 1) { Write-Note 'More than one phone is connected. Leave only the one for Phonidget plugged in.' }
        elseif ($phones | Where-Object { $_.State -eq 'unauthorized' }) {
            Write-Note 'The phone is asking whether to allow USB debugging. Unlock it and tap Allow.'
        }
        elseif (-not $told) {
            $told = $true
            Write-Host '  On the phone:'
            Write-Host '   1. Open Settings > About phone and tap "Build number" seven times.'
            Write-Host '   2. In Settings, find "Developer options" and turn on "USB debugging".'
            Write-Host '   3. Plug it into this PC, unlock it, and tap Allow when it asks.'
        }
        else { Write-Note 'No phone found yet. Try another cable: some only charge.' }
        if ((Read-Host '  Press Enter to check, or type S to skip') -match '^\s*s') { return }
    }
}

# A copy next to this file, or one built here, wins over the download.
function Get-App {
    foreach ($path in 'Phonidget.apk', 'phone\build\Phonidget.apk') {
        $local = Join-Path $PSScriptRoot $path
        if (Test-Path $local) { return $local }
    }
    $file = Join-Path $env:TEMP 'Phonidget.apk'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = 'SilentlyContinue'
    try { Invoke-WebRequest $Release -OutFile $file -UseBasicParsing; $file }
    catch { Write-Note "The download did not work: $($_.Exception.Message)" }
}

function Install-App($adb) {
    $app = Get-App
    if (-not $app) { Add-Later 'Download Phonidget.apk from the Releases page into this folder, then run setup again.'; return }
    $serial = Wait-Phone $adb
    if (-not $serial) { Add-Later 'Put the app on the phone: run setup again with the phone plugged in.'; return }
    $said = (& $adb -s $serial install -r $app 2>&1 | Out-String)
    if ($said -match 'Success') {
        Write-Good 'The app is on the phone.'
        & $adb -s $serial shell am start -n "$Package/.MainActivity" 2>&1 | Out-Null     # updating closed the panel
    }
    elseif ($said -match 'UPDATE_INCOMPATIBLE') {
        Add-Later 'The phone has a Phonidget from another source. Uninstall it on the phone, then run setup again.'
    }
    elseif ($said -match 'VERSION_DOWNGRADE') { Write-Good 'The phone already has a newer version.' }
    elseif ($said -match 'OLDER_SDK') { Add-Later 'This phone is too old: Phonidget needs Android 9 or newer.' }
    else { Add-Later "The app could not be installed: $($said.Trim())" }
}

function Start-Setup {
    Write-Host 'Phonidget setup' -ForegroundColor White
    Write-Host 'This installs what is missing. Each program comes from its own maker, under its own licence.'

    Write-Step '1. Python'
    if (-not (Set-Need ${function:Test-Python} 'Python.Python.3.12' 'Python' 'https://www.python.org/downloads/')) {
        Write-Note 'Phonidget cannot run without Python 3.10 or newer. Install it, then run setup again.'
        return
    }
    & (Join-Path $PSScriptRoot 'pc\prepare.cmd') | Out-Host
    if ($LASTEXITCODE) { return }
    Write-Good 'Phonidget is ready on this PC.'

    Write-Step '2. Phone'
    if (Set-Need ${function:Find-Adb} 'Google.PlatformTools' 'adb' 'https://developer.android.com/tools/releases/platform-tools') {
        Install-App (Find-Adb)
    }
    else { Add-Later 'Install adb (Android platform tools), then run setup again.' }

    Write-Step '3. Phone as webcam (optional)'
    if (Test-Obs) { Write-Good 'OBS Studio is already installed.' }
    elseif (Read-Yes 'Install OBS Studio for its virtual camera?') {
        if (-not (Set-Need ${function:Test-Obs} 'OBSProject.OBSStudio' 'OBS Studio' 'https://obsproject.com/')) {
            Add-Later 'The webcam needs OBS Studio. Install it from https://obsproject.com/'
        }
    }

    Write-Step '4. Phone as microphone (optional)'
    if (Test-Cable) { Write-Good 'VB-CABLE is already installed.' }
    elseif (Read-Yes 'Open the VB-CABLE download page? You install this one yourself.') {
        Start-Process 'https://vb-audio.com/Cable/'
        Write-Host '  Download it, extract the ZIP, then right-click VBCABLE_Setup_x64.exe and choose "Run as administrator".'
        Read-Host '  Press Enter when it is done' | Out-Null
        if (Test-Cable) { Add-Later 'Restart the PC once, so Windows finishes adding VB-CABLE.' }
        else { Add-Later 'VB-CABLE is not there yet. The phone microphone works after you install it and restart the PC.' }
    }

    Write-Step '5. Discord on the panel (optional)'
    if (Test-Path (Join-Path $PSScriptRoot 'pc\.discord')) { Write-Good 'Discord is already connected.' }
    elseif (Read-Yes 'Connect Discord now? It takes about 3 minutes, and the Discord app must be open.') {
        & (Join-Path $PSScriptRoot 'pc\.venv\Scripts\python.exe') (Join-Path $PSScriptRoot 'pc\discord_setup.py')
        if ($LASTEXITCODE) { Add-Later 'Discord is not connected. Run setup-discord.cmd to try again.' }
    }

    Write-Step '6. Start with Windows'
    & (Join-Path $PSScriptRoot 'install-shortcuts.ps1') | Out-Null
    Write-Good 'Phonidget starts when you sign in, and is in the Start menu.'
    Start-Process (Join-Path ([Environment]::GetFolderPath('Programs')) 'Phonidget.lnk')

    Write-Step 'Done. Look for the green phone icon by the clock, maybe behind the ^ arrow.'
    if ($script:Later) {
        Write-Host '  Still to do:'
        $script:Later | ForEach-Object { Write-Note "- $_" }
    }
    Write-Host '  Keep this folder where it is. If you move it, run setup again.'
}

if ($MyInvocation.InvocationName -ne '.') { Start-Setup }
