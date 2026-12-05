$ErrorActionPreference = "Stop"

Write-Host "=== COMPILATION DE CLICVOCAL ===" -ForegroundColor Cyan

# 1. Lecture automatique de la version dans main.py
$Version = "1.5.0"
if (Test-Path "main.py") {
    $match = Select-String -Path "main.py" -Pattern 'VERSION_ACTUELLE\s*=\s*"([^"]+)"'
    if ($match) {
        $Version = $match.Matches[0].Groups[1].Value
    }
}
Write-Host "Version detectee : v$Version" -ForegroundColor Green

# 2. Verification du modele vocal Vosk
if (-not (Test-Path "model")) {
    Write-Host "Telechargement du modele vocal francais Vosk..." -ForegroundColor Yellow
    curl.exe -L -o model.zip https://alphacephei.com/vosk/models/vosk-model-small-fr-0.22.zip
    Expand-Archive -Path model.zip -DestinationPath . -Force
    Rename-Item -Path "vosk-model-small-fr-0.22" -NewName "model"
    Remove-Item "model.zip" -Force
}

# 3. Verification des dependances Python
Write-Host "Verification des dependances Python..." -ForegroundColor Yellow
python -m pip install --upgrade pip
python -m pip install vosk sounddevice pyautogui numpy pyinstaller

# 4. Nettoyage des anciens builds
if (Test-Path "build") { Remove-Item "build" -Recurse -Force }
if (Test-Path "dist") { Remove-Item "dist" -Recurse -Force }
if (Test-Path "Output") { Remove-Item "Output" -Recurse -Force }

# 5. Compilation avec PyInstaller
$IconArgs = @()
if (Test-Path "icone.ico") {
    $IconArgs = @("--icon=icone.ico", "--add-data", "icone.ico;.")
}

Write-Host "Compilation de ClicVocal.exe avec PyInstaller..." -ForegroundColor Yellow
pyinstaller --onedir --noconsole --noconfirm `
    --name "ClicVocal" `
    @IconArgs `
    --add-data "model;model" `
    --collect-all vosk `
    --collect-all sounddevice `
    --collect-all numpy `
    main.py

# 6. Creation de l'archive portable ZIP
$ZipPath = "dist\ClicVocal_v$Version.zip"
Compress-Archive -Path "dist\ClicVocal\*" -DestinationPath $ZipPath -Force
Write-Host "-> Archive portable creee : $ZipPath" -ForegroundColor Green

# 7. Detection d'Inno Setup (versions 7, 6 ou PATH)
$IsccPath = $null
$CmdIscc = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
if ($CmdIscc) {
    $IsccPath = $CmdIscc.Source
} else {
    $Candidats = @(
        "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 7\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    )
    foreach ($c in $Candidats) {
        if (Test-Path $c) { $IsccPath = $c; break }
    }
    if (-not $IsccPath) {
        $RegPaths = @(
            "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1",
            "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1",
            "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1",
            "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1"
        )
        foreach ($rp in $RegPaths) {
            if (Test-Path $rp) {
                $instLoc = (Get-ItemProperty $rp).InstallLocation
                if ($instLoc -and (Test-Path "$instLoc\ISCC.exe")) {
                    $IsccPath = "$instLoc\ISCC.exe"
                    break
                }
            }
        }
    }
}

if ($IsccPath -and (Test-Path "installer.iss")) {
    Write-Host "Generation de l'installeur Windows avec Inno Setup ($IsccPath)..." -ForegroundColor Yellow
    $CurrentDir = (Get-Location).Path
    if ($CurrentDir.StartsWith("\\wsl")) {
        $TempBuild = Join-Path $env:TEMP "ClicVocal_InnoBuild"
        if (Test-Path $TempBuild) { Remove-Item $TempBuild -Recurse -Force }
        New-Item -ItemType Directory -Path "$TempBuild\dist" | Out-Null
        Copy-Item "installer.iss" "$TempBuild\"
        if (Test-Path "icone.ico") { Copy-Item "icone.ico" "$TempBuild\" }
        Copy-Item "dist\ClicVocal" "$TempBuild\dist\ClicVocal" -Recurse
        & $IsccPath "/DMyAppVersion=$Version" "$TempBuild\installer.iss"
        New-Item -ItemType Directory -Path "Output" -Force | Out-Null
        Copy-Item "$TempBuild\Output\*" "Output\" -Force
        Remove-Item $TempBuild -Recurse -Force
    } else {
        & $IsccPath "/DMyAppVersion=$Version" "installer.iss"
    }
    Write-Host "-> Installeur genere dans Output\Setup_ClicVocal_v$Version.exe" -ForegroundColor Green
} else {
    Write-Host "[INFO] Inno Setup non detecte. Utilisez l'archive portable : $ZipPath" -ForegroundColor Yellow
}
