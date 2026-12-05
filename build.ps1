$ErrorActionPreference = "Stop"

Write-Host "=== Compilation de ClicVocal ===" -ForegroundColor Cyan

# 1. Lecture de la version depuis main.py
$mainContent = Get-Content "main.py" -Raw
if ($mainContent -match 'VERSION_ACTUELLE\s*=\s*"([^"]+)"') {
    $Version = $Matches[1]
} else {
    $Version = "1.9.2"
}
Write-Host "Version detectee : v$Version" -ForegroundColor Green

# 2. Telechargement du modele vocal Vosk s'il est absent
if (-not (Test-Path "model")) {
    Write-Host "Telechargement du modele vocal francais Vosk..." -ForegroundColor Yellow
    curl.exe -L -o model.zip https://alphacephei.com/vosk/models/vosk-model-small-fr-0.22.zip
    Expand-Archive -Path model.zip -DestinationPath . -Force
    Rename-Item -Path "vosk-model-small-fr-0.22" -NewName "model"
    Remove-Item "model.zip" -Force
}

# 3. Installation / verification des dependances Python
Write-Host "Verification des dependances Python..." -ForegroundColor Yellow
python -m pip install --upgrade pip
pip install vosk sounddevice pyautogui numpy pystray pillow pynput pyinstaller

# 4. Nettoyage des anciens builds
if (Test-Path "build") { Remove-Item "build" -Recurse -Force }
if (Test-Path "dist") { Remove-Item "dist" -Recurse -Force }
if (-not (Test-Path "Output")) { New-Item -ItemType Directory -Path "Output" | Out-Null }

# 5. Compilation avec PyInstaller
Write-Host "Compilation de ClicVocal.exe..." -ForegroundColor Cyan
$pyiArgs = @(
    "--onedir",
    "--noconsole",
    "--noconfirm",
    "--name=ClicVocal",
    "--add-data=model;model",
    "--collect-all=vosk",
    "--collect-all=sounddevice",
    "--collect-all=numpy",
    "--collect-all=pystray",
    "--collect-all=PIL",
    "--collect-all=pynput"
)

if (Test-Path "icone.ico") {
    $pyiArgs += "--icon=icone.ico"
    $pyiArgs += "--add-data=icone.ico;."
}

$pyiArgs += "main.py"
pyinstaller @pyiArgs

# 6. Creation de l'archive portable ZIP
$zipName = "dist\ClicVocal_v$Version.zip"
Compress-Archive -Path "dist\ClicVocal\*" -DestinationPath $zipName -Force
Write-Host "Archive portable generee : $zipName" -ForegroundColor Green

# 7. Recherche d'Inno Setup (v6 ou v7) et compilation de l'installeur
$isccPaths = @(
    (Get-Command "ISCC.exe" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
    "C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
    "C:\Program Files\Inno Setup 7\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)

foreach ($regKey in @("HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1", "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1", "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1", "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1")) {
    if (Test-Path $regKey) {
        $loc = (Get-ItemProperty $regKey -ErrorAction SilentlyContinue).InstallLocation
        if ($loc) { $isccPaths += Join-Path $loc "ISCC.exe" }
    }
}

$iscc = $isccPaths | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

if ($iscc -and (Test-Path "installer.iss")) {
    Write-Host "Compilation de l'installeur avec Inno Setup ($iscc)..." -ForegroundColor Cyan
    & $iscc "/DMyAppVersion=$Version" "installer.iss"
    Write-Host "Installeur genere dans Output\Setup_ClicVocal_v$Version.exe" -ForegroundColor Green
} else {
    Write-Host "[INFO] Inno Setup non detecte ou installer.iss manquant : seul le ZIP a ete genere." -ForegroundColor Yellow
}
