# -*- coding: utf-8 -*-

MODELES_VOSK = {
    "fr": {
        "prefixe": "vosk-model-small-fr-",
        "urls": [
            "https://alphacephei.com/vosk/models/vosk-model-small-fr-0.22.zip",
            "https://sourceforge.netvosk-model-small-fr-0.22.zip/download"
        ]
    },
    "en": {
        "prefixe": "vosk-model-small-en-us-",
        "urls": [
            "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip",
            "https://sourceforge.netvosk-model-small-en-us-0.15.zip/download"
        ]
    }
}

def obtenir_urls_modele(lang):
    import re, urllib.request
    info = MODELES_VOSK.get(lang, MODELES_VOSK["fr"])
    prefixe = info["prefixe"]
    urls = []
    try:
        req = urllib.request.Request("https://alphacephei.com/vosk/models/", headers={"User-Agent": "Mozilla/5.0"})
        import ssl; ctx = ssl._create_unverified_context();
        with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        fichiers = sorted(set(re.findall(rf"({re.escape(prefixe)}[0-9.]+\.zip)", html)), reverse=True)
        if fichiers:
            dernier = fichiers[0]
            urls.append(f"https://alphacephei.com/vosk/models/{dernier}")
            urls.append(f"https://sourceforge.net{dernier}/download")
    except Exception:
        pass
    for u in info["urls"]:
        if u not in urls:
            urls.append(u)
    return urls

MOTS_PRESETS = {
    "fr": {
        "photo": ["photo"],
        "isen": ["isen", "isène", "is en", "zen"],
        "sourire": ["sourire"],
        "calypso": ["calypso", "calipso", "cali pso"],
        "imothep": ["imothep", "imhotep", "immo tep"],
        "caroline": ["caroline", "caro line"]
    },
    "en": {
        "photo": ["photo"],
        "smile": ["smile"],
        "action": ["action"],
        "click": ["click"],
        "capture": ["capture"],
        "isen": ["isen", "zen"]
    }
}

TRADUCTIONS = {
    "fr": {
        "menu_params": "⚙ Paramètres",
        "btn_loading": "Chargement...",
        "btn_start": "▶ DÉMARRER LA CAPTURE",
        "btn_stop": "⏹ ARRÊTER LA CAPTURE",
        "tip_btn_action": "Démarre ou arrête l'écoute du mot déclencheur",
        "status_init": "Initialisation du moteur vocal...",
        "status_ready": "Prêt. Cliquez pour démarrer.",
        "status_listening": "🎤 Écoute active... Dites « {mot} »",
        "status_paused": "Capture en pause.",
        "status_delay": "⏳ Mot « {mot} » détecté (action dans {delai:.1f}s)...",
        "status_triggered": "✅ Mot « {mot} » détecté → Action exécutée !",
        "status_mic_err": "Erreur microphone.",
        "summary_fmt": "Mot : « {mot} »  |  Action : {act}",
        "macro_steps": "Macro ({nb} étape{s})",
        "act_right": "Clic Droit",
        "act_left": "Clic Gauche",
        "act_double": "Double-Clic",
        "tray_show": "Afficher ClicVocal",
        "tray_toggle": "Démarrer / Arrêter la capture",
        "tray_params": "Paramètres",
        "tray_quit": "Quitter",
        "tray_paused": "ClicVocal (En pause)",
        "tray_active": "ClicVocal (Actif : '{mot}')",
        "win_params_title": "Paramètres - ClicVocal",
        "lbl_lang": "Langue / Language :",
        "lbl_mic": "Microphone :",
        "tip_refresh_mic": "Actualiser la liste des microphones",
        "lbl_level": "Niveau :",
        "lbl_word": "Mot déclencheur (liste ou saisie libre) :",
        "lbl_action": "Action à exécuter :",
        "preset_right": "Souris : Clic Droit",
        "preset_left": "Souris : Clic Gauche",
        "preset_double": "Souris : Double-Clic",
        "preset_enter": "Clavier : Entrée",
        "preset_space": "Clavier : Espace",
        "preset_custom_key": "Clavier : Raccourci personnalisé...",
        "preset_macro": "Macro : Enchaînement / Enregistrement...",
        "btn_config": "⚙ Config.",
        "tip_config": "Définir un raccourci clavier ou enregistrer/éditer la macro",
        "lbl_macro_active": "Macro active : {nb} étape(s) configurée(s)",
        "lbl_key_active": "Touche active : [{keys}]",
        "lbl_press_key": "🔴 Appuyez maintenant sur une touche ou combinaison...",
        "chk_fixed_pos": "Cliquer à position fixe ({x}, {y})",
        "btn_target": "🎯 Cibler (3s)",
        "btn_target_wait": "Placez la souris ({s}s)...",
        "tip_target": "Mémorise la position de votre souris après 3 secondes",
        "lbl_delay": "Délai avant action (sec) :",
        "lbl_wav": "Son de confirmation (.wav) :",
        "lbl_wav_default": "Bip intégré par défaut",
        "dlg_wav_title": "Choisir un fichier audio WAV",
        "dlg_wav_filter": "Fichiers WAV",
        "chk_topmost": "Garder ClicVocal toujours au premier plan",
        "chk_autostart": "Lancer automatiquement au démarrage de Windows",
        "btn_save": "✔ Enregistrer",
        "lbl_footer": "v{ver} • par orocheco",
        "btn_updates": "🔄 Mises à jour",
        "win_macro_title": "Éditeur & Enregistreur de Macro",
        "grp_macro_rec": "Enregistrement en direct (Souris + Clavier)",
        "chk_macro_pauses": "Inclure les pauses entre chaque action",
        "lbl_macro_hint": "Cliquez sur Enregistrer, faites vos actions, puis appuyez sur ÉCHAP.",
        "btn_macro_rec": "🔴 Enregistrer en direct (Échap pour arrêter)",
        "btn_macro_rec_wait": "⏳ Enregistrement en cours... (ÉCHAP pour stopper)",
        "lbl_macro_steps": "Étapes de la macro :",
        "lbl_macro_done": "✅ {nb} étape(s) enregistrée(s) !",
        "lbl_macro_none": "Aucune action enregistrée.",
        "grp_macro_add": "Ajouter manuellement une étape",
        "btn_macro_add": "+ Ajouter",
        "btn_macro_save": "✔ Valider la Macro",
        "step_right": "Clic Droit",
        "step_left": "Clic Gauche",
        "step_double": "Double-Clic",
        "step_enter": "Touche Entrée",
        "step_space": "Barre Espace",
        "step_tab": "Touche Tabulation",
        "step_pause": "Pause ({s} s)",
        "step_key": "Touche [{keys}]",
        "dl_title": "Téléchargement du modèle vocal",
        "dl_msg": "Téléchargement du pack vocal ({lang}) en cours...\nVeuillez patienter.",
        "dl_extract": "Extraction du modèle vocal...",
        "dl_err": "Échec du téléchargement du modèle vocal :\n{err}",
        "err_title": "Erreur",
        "err_startup": "Impossible de modifier le démarrage Windows :\n{err}",
        "err_model_title": "Erreur Modèle",
        "err_model": "Impossible de charger le modèle vocal :\n{err}",
        "err_no_mic_title": "Microphone introuvable",
        "err_no_mic": "Aucun microphone détecté sur cet ordinateur.",
        "err_mic_unplugged": "Le microphone a été débranché.",
        "err_audio_title": "Erreur Audio",
        "err_audio": "Problème avec le microphone :\n{err}",
        "err_empty_word": "Veuillez saisir ou choisir un mot déclencheur.",
        "upd_uptodate_title": "À jour",
        "upd_none": "Aucune mise à jour publiée sur GitHub pour le moment.",
        "upd_latest": "Vous utilisez déjà la dernière version (v{ver}).",
        "upd_unavail_title": "Vérification impossible",
        "upd_srv_err": "Erreur serveur GitHub ({code}).",
        "upd_net_err": "Impossible de contacter GitHub :\n{err}",
        "upd_avail_title": "Mise à jour disponible",
        "upd_avail_msg": "Une nouvelle version de ClicVocal (v{new}) est disponible (actuelle : v{cur}).\n\nVoulez-vous la télécharger et l'installer maintenant ?",
        "upd_dl_err_title": "Erreur de mise à jour",
        "upd_dl_err": "Échec du téléchargement :\n{err}"
    },
    "en": {
        "menu_params": "⚙ Settings",
        "btn_loading": "Loading...",
        "btn_start": "▶ START LISTENING",
        "btn_stop": "⏹ STOP LISTENING",
        "tip_btn_action": "Start or stop listening for the trigger word",
        "status_init": "Initializing speech engine...",
        "status_ready": "Ready. Click to start.",
        "status_listening": "🎤 Listening... Say « {mot} »",
        "status_paused": "Capture paused.",
        "status_delay": "⏳ Word « {mot} » detected (action in {delai:.1f}s)...",
        "status_triggered": "✅ Word « {mot} » detected → Action executed!",
        "status_mic_err": "Microphone error.",
        "summary_fmt": "Word: « {mot} »  |  Action: {act}",
        "macro_steps": "Macro ({nb} step{s})",
        "act_right": "Right Click",
        "act_left": "Left Click",
        "act_double": "Double Click",
        "tray_show": "Show ClicVocal",
        "tray_toggle": "Start / Stop listening",
        "tray_params": "Settings",
        "tray_quit": "Quit",
        "tray_paused": "ClicVocal (Paused)",
        "tray_active": "ClicVocal (Active: '{mot}')",
        "win_params_title": "Settings - ClicVocal",
        "lbl_lang": "Language / Langue :",
        "lbl_mic": "Microphone:",
        "tip_refresh_mic": "Refresh microphone list",
        "lbl_level": "Level:",
        "lbl_word": "Trigger word (list or custom text):",
        "lbl_action": "Action to perform:",
        "preset_right": "Mouse: Right Click",
        "preset_left": "Mouse: Left Click",
        "preset_double": "Mouse: Double Click",
        "preset_enter": "Keyboard: Enter",
        "preset_space": "Keyboard: Space",
        "preset_custom_key": "Keyboard: Custom shortcut...",
        "preset_macro": "Macro: Sequence / Recording...",
        "btn_config": "⚙ Config.",
        "tip_config": "Set a keyboard shortcut or record/edit a macro",
        "lbl_macro_active": "Active macro: {nb} step(s) configured",
        "lbl_key_active": "Active key: [{keys}]",
        "lbl_press_key": "🔴 Press a key or key combination now...",
        "chk_fixed_pos": "Click at fixed position ({x}, {y})",
        "btn_target": "🎯 Target (3s)",
        "btn_target_wait": "Place mouse ({s}s)...",
        "tip_target": "Captures your mouse position after 3 seconds",
        "lbl_delay": "Delay before action (sec):",
        "lbl_wav": "Confirmation sound (.wav):",
        "lbl_wav_default": "Default built-in beep",
        "dlg_wav_title": "Select a WAV audio file",
        "dlg_wav_filter": "WAV files",
        "chk_topmost": "Keep ClicVocal always on top",
        "chk_autostart": "Launch automatically at Windows startup",
        "btn_save": "✔ Save",
        "lbl_footer": "v{ver} • by orocheco",
        "btn_updates": "🔄 Check Updates",
        "win_macro_title": "Macro Editor & Recorder",
        "grp_macro_rec": "Live Recording (Mouse + Keyboard)",
        "chk_macro_pauses": "Include pauses between each action",
        "lbl_macro_hint": "Click Record, perform your actions, then press ESC.",
        "btn_macro_rec": "🔴 Record Live (Press ESC to stop)",
        "btn_macro_rec_wait": "⏳ Recording... (Press ESC to stop)",
        "lbl_macro_steps": "Macro steps:",
        "lbl_macro_done": "✅ {nb} step(s) recorded!",
        "lbl_macro_none": "No actions recorded.",
        "grp_macro_add": "Manually add a step",
        "btn_macro_add": "+ Add",
        "btn_macro_save": "✔ Save Macro",
        "step_right": "Right Click",
        "step_left": "Left Click",
        "step_double": "Double Click",
        "step_enter": "Enter Key",
        "step_space": "Spacebar",
        "step_tab": "Tab Key",
        "step_pause": "Pause ({s} s)",
        "step_key": "Key [{keys}]",
        "dl_title": "Downloading Speech Model",
        "dl_msg": "Downloading voice pack ({lang})...\nPlease wait.",
        "dl_extract": "Extracting speech model...",
        "dl_err": "Failed to download speech model:\n{err}",
        "err_title": "Error",
        "err_startup": "Unable to update Windows startup settings:\n{err}",
        "err_model_title": "Model Error",
        "err_model": "Unable to load speech model:\n{err}",
        "err_no_mic_title": "Microphone Not Found",
        "err_no_mic": "No microphone detected on this computer.",
        "err_mic_unplugged": "The microphone was unplugged.",
        "err_audio_title": "Audio Error",
        "err_audio": "Microphone problem:\n{err}",
        "err_empty_word": "Please enter or select a trigger word.",
        "upd_uptodate_title": "Up to Date",
        "upd_none": "No updates published on GitHub yet.",
        "upd_latest": "You are already using the latest version (v{ver}).",
        "upd_unavail_title": "Check Unavailable",
        "upd_srv_err": "GitHub server error ({code}).",
        "upd_net_err": "Unable to reach GitHub:\n{err}",
        "upd_avail_title": "Update Available",
        "upd_avail_msg": "A new version of ClicVocal (v{new}) is available (current: v{cur}).\n\nWould you like to download and install it now?",
        "upd_dl_err_title": "Update Error",
        "upd_dl_err": "Download failed:\n{err}"
    }
}




