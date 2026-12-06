$ErrorActionPreference = "Stop"

Write-Host "=== Compilation de ClicVocal ===" -ForegroundColor Cyan

# 1. Lecture de la version depuis main.py
$mainContent = Get-Content "main.py" -Raw
if ($mainContent -match 'VERSION_ACTUELLE\s*=\s*"([^"]+)"') {
    $Version = $Matches[1]
} else {
    $Version = "2.0.0"
}
Write-Host "Version detectee : v$Version" -ForegroundColor Green

# 2. Telechargement dynamique du modele par defaut depuis locales.py
if (-not (Test-Path "model")) {
    Write-Host "Recuperation des URLs du modele depuis locales.py..." -ForegroundColor Yellow
    $urlsJson = python -c "import json; from locales import MODELES_VOSK; print(json.dumps(MODELES_VOSK['fr']['urls']))"
    $urls = $urlsJson | ConvertFrom-Json

    $downloaded = $false
    foreach ($u in $urls) {
        try {
            Write-Host "Telechargement depuis : $u" -ForegroundColor Gray
            Invoke-WebRequest -Uri $u -OutFile "model.zip" -UserAgent "Mozilla/5.0" -UseBasicParsing
            if ((Test-Path "model.zip") -and ((Get-Item "model.zip").Length -gt 10MB)) {
                $downloaded = $true
                break
            }
        } catch {
            Write-Host "Echec sur $u : $ErrorActionPreference = "Stop"

Write-Host "=== Compilation de ClicVocal ===" -ForegroundColor Cyan

# 1. Lecture de la version depuis main.py
$mainContent = Get-Content "main.py" -Raw
if ($mainContent -match 'VERSION_ACTUELLE\s*=\s*"([^"]+)"') {
    $Version = $Matches[1]
} else {
    $Version = "2.0.0"
}
Write-Host "Version detectee : v$Version" -ForegroundColor Green

# 2. Telechargement dynamique du modele par defaut depuis locales.py
if (-not (Test-Path "model")) {
    Write-Host "Recuperation de l'URL du modele depuis locales.py..." -ForegroundColor Yellow
    $modelUrl = python -c "from locales import MODELES_VOSK; print(MODELES_VOSK['fr']['url'])"
    $zipName = [System.IO.Path]::GetFileName(([Uri]$modelUrl).AbsolutePath)
    $urls = @(
        $modelUrl,
        "https://sourceforge.net"
    )

    $downloaded = $false
    foreach ($u in $urls) {
        try {
            Write-Host "Telechargement depuis : $u" -ForegroundColor Gray
            Invoke-WebRequest -Uri $u -OutFile "model.zip" -UserAgent "Mozilla/5.0" -UseBasicParsing
            if ((Test-Path "model.zip") -and ((Get-Item "model.zip").Length -gt 10MB)) {
                $downloaded = $true
                break
            }
        } catch {
            Write-Host "Echec sur $u : $_" -ForegroundColor DarkYellow
        }
    }
    if (-not $downloaded) {
        throw "Impossible de telecharger un fichier model.zip valide (> 10 Mo)."
    }

    if (Test-Path "temp_model") { Remove-Item "temp_model" -Recurse -Force }
    Expand-Archive -Path "model.zip" -DestinationPath "temp_model" -Force
    $extractedDir = Get-ChildItem -Path "temp_model" -Directory | Select-Object -First 1
    Move-Item -Path $extractedDir.FullName -Destination "model"
    Remove-Item "temp_model" -Recurse -Force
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
$zipOut = "dist\ClicVocal_v$Version.zip"
Compress-Archive -Path "dist\ClicVocal\*" -DestinationPath $zipOut -Force
Write-Host "Archive portable generee : $zipOut" -ForegroundColor Green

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
" -ForegroundColor DarkYellow
        }
    }
    if (-not $downloaded) {
        throw "Impossible de telecharger un fichier model.zip valide (> 10 Mo)."
    }

    if (Test-Path "temp_model") { Remove-Item "temp_model" -Recurse -Force }
    Expand-Archive -Path "model.zip" -DestinationPath "temp_model" -Force
    $extractedDir = Get-ChildItem -Path "temp_model" -Directory | Select-Object -First 1
    Move-Item -Path $extractedDir.FullName -Destination "model"
    Remove-Item "temp_model" -Recurse -Force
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
$zipOut = "dist\ClicVocal_v$Version.zip"
Compress-Archive -Path "dist\ClicVocal\*" -DestinationPath $zipOut -Force
Write-Host "Archive portable generee : $zipOut" -ForegroundColor Green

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

