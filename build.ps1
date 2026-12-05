$ErrorActionPreference = "Stop"

Write-Host "=== COMPILATION DE CLICVOCAL ===" -ForegroundColor Cyan

# 1. Récupération automatique de la version depuis main.py
$mainContent = Get-Content "main.py" -Raw
if ($mainContent -match 'VERSION_ACTUELLE\s*=\s*"([^"]+)"') {
    $Version = $Matches[1]
} else {
    $Version = "1.6.0"
}
Write-Host "[OK] Version détectée : v$Version" -ForegroundColor Green

# 2. Vérification / téléchargement du modèle vocal français
if (-not (Test-Path "model")) {
    Write-Host "[INFO] Téléchargement du modèle vocal français Vosk..." -ForegroundColor Yellow
    curl.exe -L -o model.zip https://alphacephei.com/vosk/models/vosk-model-small-fr-0.22.zip
    Expand-Archive -Path model.zip -DestinationPath . -Force
    Rename-Item -Path "vosk-model-small-fr-0.22" -NewName "model"
    Remove-Item "model.zip" -Force
}

# 3. Installation des dépendances Python (incluant pystray et pillow pour la zone de notification)
Write-Host "[INFO] Vérification des dépendances Python..." -ForegroundColor Yellow
pip install --upgrade vosk sounddevice pyautogui numpy pystray pillow pyinstaller

# 4. Nettoyage des anciens builds
if (Test-Path "build") { Remove-Item "build" -Recurse -Force }
if (Test-Path "dist") { Remove-Item "dist" -Recurse -Force }
if (-not (Test-Path "Output")) { New-Item -ItemType Directory -Path "Output" | Out-Null }

# 5. Compilation PyInstaller
$iconArg = @()
$addIconArg = @()
if (Test-Path "icone.ico") {
    $iconArg = @("--icon=icone.ico")
    $addIconArg = @("--add-data", "icone.ico;.")
}

Write-Host "[INFO] Compilation de ClicVocal.exe..." -ForegroundColor Yellow
pyinstaller --onedir --noconsole --noconfirm `
    --name "ClicVocal" `
    @iconArg `
    @addIconArg `
    --add-data "model;model" `
    --collect-all vosk `
    --collect-all sounddevice `
    --collect-all numpy `
    --collect-all pystray `
    --collect-all PIL `
    main.py

# 6. Création de l'archive portable ZIP
$zipPath = "dist\ClicVocal_v$Version.zip"
Compress-Archive -Path "dist\ClicVocal" -DestinationPath $zipPath -Force
Write-Host "[OK] Archive portable générée : $zipPath" -ForegroundColor Green

# 7. Détection universelle d'Inno Setup (v6 ou v7)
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
            $loc = (Get-ItemProperty $rp -ErrorAction SilentlyContinue).InstallLocation
            if ($loc -and (Test-Path (Join-Path $loc "ISCC.exe"))) {
                $iscc = Join-Path $loc "ISCC.exe"
                break
            }
        }
    }
    if (-not $iscc) {
        $candidats = @(
            "C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
            "C:\Program Files\Inno Setup 7\ISCC.exe",
            "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
            "C:\Program Files\Inno Setup 6\ISCC.exe"
        )
        foreach ($c in $candidats) {
            if (Test-Path $c) { $iscc = $c; break }
        }
    }
}

if ($iscc -and (Test-Path "installer.iss")) {
    Write-Host "[INFO] Compilation de l'installeur avec Inno Setup ($iscc)..." -ForegroundColor Yellow
    $currentPath = (Get-Location).Path
    if ($currentPath.StartsWith("\\")) {
        $tempBuild = Join-Path $env:TEMP "ClicVocal_InnoBuild"
        if (Test-Path $tempBuild) { Remove-Item $tempBuild -Recurse -Force }
        New-Item -ItemType Directory -Path "$tempBuild\dist" | Out-Null
        New-Item -ItemType Directory -Path "$tempBuild\Output" | Out-Null
        Copy-Item "installer.iss" "$tempBuild\"
        if (Test-Path "icone.ico") { Copy-Item "icone.ico" "$tempBuild\" }
        Copy-Item "dist\ClicVocal" "$tempBuild\dist\" -Recurse
        & $iscc "/DMyAppVersion=$Version" "$tempBuild\installer.iss"
        Copy-Item "$tempBuild\Output\*.exe" "Output\" -Force
        Remove-Item $tempBuild -Recurse -Force
    } else {
        & $iscc "/DMyAppVersion=$Version" "installer.iss"
    }
    Write-Host "[OK] Installeur généré dans Output\Setup_ClicVocal_v$Version.exe" -ForegroundColor Green
} else {
    Write-Host "[INFO] Inno Setup non détecté : seul le .zip portable a été généré." -ForegroundColor Yellow
}
