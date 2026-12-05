# Script de compilation tout-en-un : PyInstaller + Archive ZIP + Inno Setup (6 & 7)
$ErrorActionPreference = "Stop"

Write-Host "=== COMPILATION DECLENCHEUR VOCAL WEBAURION ===" -ForegroundColor Cyan

# 1. Verification du fichier source
$sourceFile = if (Test-Path "main.py") { "main.py" } else { Get-ChildItem -Filter "main-v*.py" | Sort-Object Name -Descending | Select-Object -First 1 -ExpandProperty Name }
if (-not $sourceFile) {
    Write-Host "[ERREUR] Aucun fichier main.py trouve dans ce dossier." -ForegroundColor Red
    exit 1
}
Write-Host "-> Fichier source utilise : $sourceFile" -ForegroundColor Green

# Extraction du numero de version depuis main.py
$version = "1.4.0"
$match = Select-String -Path $sourceFile -Pattern 'VERSION_ACTUELLE\s*=\s*"([^"]+)"'
if ($match) {
    $version = $match.Matches[0].Groups[1].Value
}
Write-Host "-> Version detectee : v$version" -ForegroundColor Green

# 2. Verification ou telechargement du modele vocal Vosk
if (-not (Test-Path "model")) {
    Write-Host "-> Dossier 'model' absent. Telechargement du modele vocal francais Vosk (40 Mo)..." -ForegroundColor Yellow
    curl.exe -L -o model.zip https://alphacephei.com/vosk/models/vosk-model-small-fr-0.22.zip
    Expand-Archive -Path model.zip -DestinationPath . -Force
    Rename-Item -Path "vosk-model-small-fr-0.22" -NewName "model"
    Remove-Item "model.zip" -Force
}

# 3. Verification des dependances Python
Write-Host "-> Verification des bibliotheques Python..." -ForegroundColor Yellow
pip install --quiet --upgrade vosk sounddevice pyautogui numpy pyinstaller

# 4. Nettoyage des anciens builds
if (Test-Path "build") { Remove-Item "build" -Recurse -Force }
if (Test-Path "dist") { Remove-Item "dist" -Recurse -Force }

# 5. Compilation avec PyInstaller
Write-Host "-> Compilation de DeclencheurVocal.exe..." -ForegroundColor Yellow
$pyArgs = @(
    "--onedir",
    "--noconsole",
    "--noconfirm",
    "--name=DeclencheurVocal",
    "--add-data=model;model",
    "--collect-all=vosk",
    "--collect-all=sounddevice",
    "--collect-all=numpy"
)

if (Test-Path "icone.ico") {
    $pyArgs += "--icon=icone.ico"
    $pyArgs += "--add-data=icone.ico;."
}

$pyArgs += $sourceFile
pyinstaller @pyArgs

if (-not (Test-Path "dist\DeclencheurVocal\DeclencheurVocal.exe")) {
    Write-Host "[ERREUR] Echec de la compilation PyInstaller." -ForegroundColor Red
    exit 1
}

# 6. Creation de l'archive portable ZIP
$zipName = "dist\DeclencheurVocal_WebAurion_v$version.zip"
Compress-Archive -Path "dist\DeclencheurVocal\*" -DestinationPath $zipName -Force
Write-Host "-> Archive portable creee : $zipName" -ForegroundColor Green

# 7. Recherche automatique d'Inno Setup (Versions 7, 6 ou PATH)
$iscc = $null
$cmdIscc = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
if ($cmdIscc) {
    $iscc = $cmdIscc.Source
} else {
    $regPaths = @(
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1",
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1",
        "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1",
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1",
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1",
        "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1"
    )
    foreach ($rp in $regPaths) {
        if (Test-Path $rp) {
            $loc = (Get-ItemProperty $rp -ErrorAction SilentlyContinue)."InstallLocation"
            if ($loc -and (Test-Path (Join-Path $loc "ISCC.exe"))) {
                $iscc = Join-Path $loc "ISCC.exe"
                break
            }
        }
    }
    if (-not $iscc) {
        $candidats = @(
            "$env:ProgramFiles\Inno Setup 7\ISCC.exe",
            "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
            "$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe",
            "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
            "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
            "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
        )
        foreach ($c in $candidats) {
            if (Test-Path $c) { $iscc = $c; break }
        }
    }
}

# 8. Compilation de l'installeur Windows via Inno Setup
if ($iscc -and (Test-Path "installer.iss")) {
    Write-Host "-> Inno Setup detecte : $iscc" -ForegroundColor Green
    Write-Host "-> Generation de l'installeur Windows..." -ForegroundColor Yellow

    if (-not (Test-Path "Output")) { New-Item -ItemType Directory -Path "Output" | Out-Null }

    $currentDir = (Get-Location).Path
    if ($currentDir.StartsWith("\\")) {
        # Gestion des chemins reseau WSL (\wsl.localhost\...) mal supportes par ISCC.exe
        $tempBuild = Join-Path $env:TEMP "InnoBuild_DeclencheurVocal"
        if (Test-Path $tempBuild) { Remove-Item $tempBuild -Recurse -Force }
        New-Item -ItemType Directory -Path "$tempBuild\dist" | Out-Null
        New-Item -ItemType Directory -Path "$tempBuild\Output" | Out-Null

        Copy-Item "installer.iss" "$tempBuild\"
        if (Test-Path "icone.ico") { Copy-Item "icone.ico" "$tempBuild\" }
        Copy-Item "dist\DeclencheurVocal" "$tempBuild\dist\" -Recurse

        & $iscc "/DMyAppVersion=$version" "$tempBuild\installer.iss"
        Copy-Item "$tempBuild\Output\*.exe" "Output\" -Force
        Remove-Item $tempBuild -Recurse -Force
    } else {
        & $iscc "/DMyAppVersion=$version" "installer.iss"
    }

    Write-Host "=== TERMINE ! Installeur disponible dans le dossier Output\ ===" -ForegroundColor Cyan
    explorer.exe "Output"
} else {
    Write-Host "[INFO] Inno Setup ou installer.iss introuvable. Utilisez l'archive portable : $zipName" -ForegroundColor Yellow
    explorer.exe "dist"
}
