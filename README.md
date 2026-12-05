# Déclencheur Vocal WebAurion

Outil léger de reconnaissance vocale hors-ligne (basé sur Vosk) permettant de déclencher un clic souris ou un raccourci clavier à la voix pour la prise de photos trombinoscope sous WebAurion.

## Fonctionnalités
- **100 % hors-ligne** : utilise un modèle vocal français embarqué (aucun envoi audio sur Internet).
- **Mots déclencheurs exclusifs** : `photo`, `isen`, `sourire`, `calypso`, `imothep`, `caroline`.
- **Actions configurables** : Clic droit, Clic gauche, Double-clic, ou n'importe quelle touche / combinaison de touches.
- **Délai ajustable & son personnalisé** : temps d'attente de 0 à 5 secondes et support des fichiers `.wav` personnalisés.
- **Mises à jour automatiques** via GitHub Releases.

## Compilation de l'installeur Windows
1. Renseignez votre dépôt GitHub dans `main.py` (`GITHUB_REPO = "votre-compte/votre-depot"`).
2. Exécutez `build.ps1` dans PowerShell :
   ```powershell
   .\build.ps1
   ```
3. Le script télécharge automatiquement le modèle vocal si besoin, compile l'application et génère `Output\Setup_DeclencheurVocal_WebAurion.exe`.

## Publier une mise à jour sur GitHub
1. Incrémentez `VERSION_ACTUELLE` dans `main.py` (ex. `"1.5.0"`).
2. Relancez `.\build.ps1` (qui synchronise automatiquement la version dans Inno Setup).
3. Sur GitHub, créez une nouvelle **Release** avec le tag `v1.5.0` et joignez le fichier `Output\Setup_DeclencheurVocal_WebAurion.exe`.
