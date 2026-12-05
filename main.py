import os
import sys
import json
import wave
import queue
import ctypes
import winreg
import tempfile
import threading
import subprocess
import urllib.error
import urllib.request
import numpy as np
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import sounddevice as sd
from vosk import Model, KaldiRecognizer
import pyautogui

APP_NAME = "ClicVocal"
AUTEUR = "orocheco"
VERSION_ACTUELLE = "1.5.0"
GITHUB_REPO = "orocheco/isen-click-vocal"
REG_PATH = r"Software\ClicVocal"

MOTS_DISPONIBLES = {
    "photo": ["photo"],
    "isen": ["isen", "isène", "is en", "zen"],
    "sourire": ["sourire"],
    "calypso": ["calypso", "calipso", "cali pso"],
    "imothep": ["imothep", "imhotep", "immo tep"],
    "caroline": ["caroline", "caro line"]
}

MAP_TOUCHES = {
    "Return": "enter", "KP_Enter": "enter",
    "space": "space", "BackSpace": "backspace", "Tab": "tab",
    "Escape": "esc", "Delete": "delete", "Insert": "insert",
    "Home": "home", "End": "end", "Prior": "pageup", "Next": "pagedown",
    "Up": "up", "Down": "down", "Left": "left", "Right": "right",
    "Control_L": "ctrl", "Control_R": "ctrl",
    "Alt_L": "alt", "Alt_R": "alt",
    "Shift_L": "shift", "Shift_R": "shift",
    "Win_L": "win", "Win_R": "win"
}
for i in range(1, 13):
    MAP_TOUCHES[f"F{i}"] = f"f{i}"


class ToolTip:
    def __init__(self, widget, texte):
        self.widget = widget
        self.texte = texte
        self.tipwindow = None
        self.widget.bind("<Enter>", self.afficher)
        self.widget.bind("<Leave>", self.masquer)

    def afficher(self, event=None):
        if self.tipwindow or not self.texte:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self.tipwindow = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_attributes("-topmost", True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(
            tw, text=self.texte, justify="left",
            background="#ffffe0", foreground="#111111",
            relief="solid", borderwidth=1,
            font=("Segoe UI", 8), padx=6, pady=3
        )
        label.pack()

    def masquer(self, event=None):
        if self.tipwindow:
            self.tipwindow.destroy()
            self.tipwindow = None


class ClicVocalApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_NAME} v{VERSION_ACTUELLE}")
        self.root.geometry("330x165")
        self.root.resizable(False, False)

        self.appliquer_icone(self.root)

        self.ecoute_active = False
        self.model = None
        self.q = queue.Queue()
        self.micros = {}

        # Valeurs par défaut
        self.micro_sauvegarde = ""
        self.mot_choisi = "photo"
        self.type_action = "souris"
        self.valeur_action = "right"
        self.delai_secondes = 0.0
        self.fichier_son = ""
        self.toujours_premier_plan = True

        self.charger_config_registre()
        self.root.wm_attributes("-topmost", self.toujours_premier_plan)

        self.creer_menu()
        self.creer_interface()

        threading.Thread(target=self.prechauffer_audio, daemon=True).start()
        threading.Thread(target=self.charger_modele, daemon=True).start()
        self.root.after(2500, lambda: self.verifier_mise_a_jour(silencieux=True))

    def appliquer_icone(self, fenetre):
        try:
            chemin_base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
            chemin_ico = os.path.join(chemin_base, "icone.ico")
            if os.path.isfile(chemin_ico):
                fenetre.iconbitmap(chemin_ico)
        except Exception:
            pass

    def charger_config_registre(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ) as key:
                self.micro_sauvegarde, _ = winreg.QueryValueEx(key, "Micro")
                mot, _ = winreg.QueryValueEx(key, "Mot")
                if mot in MOTS_DISPONIBLES:
                    self.mot_choisi = mot
                self.type_action, _ = winreg.QueryValueEx(key, "TypeAction")
                val_raw, _ = winreg.QueryValueEx(key, "ValeurAction")
                if self.type_action == "clavier":
                    self.valeur_action = json.loads(val_raw)
                else:
                    self.valeur_action = str(val_raw)
                delai_str, _ = winreg.QueryValueEx(key, "Delai")
                self.delai_secondes = float(delai_str)
                son, _ = winreg.QueryValueEx(key, "FichierSon")
                if son and os.path.isfile(son):
                    self.fichier_son = son
                top_int, _ = winreg.QueryValueEx(key, "ToujoursPremierPlan")
                self.toujours_premier_plan = bool(int(top_int))
        except FileNotFoundError:
            pass
        except Exception:
            pass

    def sauvegarder_config_registre(self):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
                winreg.SetValueEx(key, "Micro", 0, winreg.REG_SZ, self.micro_sauvegarde)
                winreg.SetValueEx(key, "Mot", 0, winreg.REG_SZ, self.mot_choisi)
                winreg.SetValueEx(key, "TypeAction", 0, winreg.REG_SZ, self.type_action)
                val_to_save = json.dumps(self.valeur_action) if isinstance(self.valeur_action, list) else str(self.valeur_action)
                winreg.SetValueEx(key, "ValeurAction", 0, winreg.REG_SZ, val_to_save)
                winreg.SetValueEx(key, "Delai", 0, winreg.REG_SZ, str(self.delai_secondes))
                winreg.SetValueEx(key, "FichierSon", 0, winreg.REG_SZ, self.fichier_son)
                winreg.SetValueEx(key, "ToujoursPremierPlan", 0, winreg.REG_DWORD, 1 if self.toujours_premier_plan else 0)
        except Exception:
            pass

    def creer_menu(self):
        menubar = tk.Menu(self.root)
        menubar.add_command(label="⚙ Paramètres", command=self.ouvrir_parametres)
        menubar.add_command(label="🔄 Mises à jour", command=lambda: self.verifier_mise_a_jour(silencieux=False))
        menubar.add_command(label="ℹ À propos", command=self.afficher_a_propos)
        self.root.config(menu=menubar)

    def afficher_a_propos(self):
        messagebox.showinfo(
            f"À propos de {APP_NAME}",
            f"{APP_NAME} - Déclencheur vocal\n"
            f"Version : v{VERSION_ACTUELLE}\n"
            f"Auteur : {AUTEUR}\n\n"
            f"Dépôt GitHub : https://github.com/{GITHUB_REPO}"
        )

    def formater_action_courte(self):
        if self.type_action == "souris":
            mapping = {"right": "Clic Droit", "left": "Clic Gauche", "double": "Double-Clic"}
            return mapping.get(str(self.valeur_action), "Clic Droit")
        if isinstance(self.valeur_action, list):
            return "+".join(t.upper() for t in self.valeur_action)
        return str(self.valeur_action).upper()

    def formater_resume(self):
        delai_txt = f" | Délai : {self.delai_secondes:.1f}s" if self.delai_secondes > 0 else ""
        return f"Mot : « {self.mot_choisi.upper()} »  →  {self.formater_action_courte()}{delai_txt}"

    def creer_interface(self):
        frame = tk.Frame(self.root, padx=16, pady=12)
        frame.pack(fill="both", expand=True)

        self.btn_capture = tk.Button(
            frame,
            text="Chargement du modèle...",
            font=("Segoe UI", 11, "bold"),
            bg="#9e9e9e",
            fg="white",
            activebackground="#218838",
            activeforeground="white",
            state="disabled",
            height=2,
            cursor="hand2",
            command=self.basculer_capture
        )
        self.btn_capture.pack(fill="x", pady=(2, 8))
        ToolTip(self.btn_capture, "Démarrer ou arrêter la reconnaissance vocale")

        self.lbl_resume = tk.Label(frame, text=self.formater_resume(), font=("Segoe UI", 8, "bold"), fg="#444444")
        self.lbl_resume.pack()

        self.lbl_statut = tk.Label(frame, text="Initialisation du moteur vocal...", font=("Segoe UI", 8, "italic"), fg="gray")
        self.lbl_statut.pack(pady=(3, 0))

    def rafraichir_resume(self):
        self.lbl_resume.config(text=self.formater_resume())

    def prechauffer_audio(self):
        try:
            silence = np.zeros(int(44100 * 0.05), dtype=np.float32)
            sd.play(silence, samplerate=44100, blocking=True)
        except Exception:
            pass

    def jouer_son_confirmation(self):
        def _play():
            try:
                if self.fichier_son and os.path.isfile(self.fichier_son):
                    with wave.open(self.fichier_son, "rb") as wf:
                        fs = wf.getframerate()
                        n_channels = wf.getnchannels()
                        sampwidth = wf.getsampwidth()
                        raw = wf.readframes(wf.getnframes())
                    if sampwidth == 1:
                        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
                    elif sampwidth == 2:
                        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                    elif sampwidth == 4:
                        data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
                    else:
                        raise ValueError("Format WAV non supporté")
                    if n_channels > 1:
                        data = data.reshape(-1, n_channels)
                    amorce = np.zeros((int(fs * 0.15), n_channels) if n_channels > 1 else int(fs * 0.15), dtype=np.float32)
                    signal = np.concatenate([amorce, data])
                    sd.play(signal, samplerate=fs, blocking=True)
                    return
                elif self.fichier_son:
                    self.fichier_son = ""
                    self.sauvegarder_config_registre()
            except Exception:
                pass

            try:
                fs = 44100
                amorce = np.zeros(int(fs * 0.15), dtype=np.float32)
                t1 = np.linspace(0, 0.09, int(fs * 0.09), False)
                t2 = np.linspace(0, 0.12, int(fs * 0.12), False)
                bip1 = 0.45 * np.sin(2 * np.pi * 880 * t1)
                silence = np.zeros(int(fs * 0.03), dtype=np.float32)
                bip2 = 0.45 * np.sin(2 * np.pi * 1318.5 * t2)
                signal = np.concatenate([amorce, bip1, silence, bip2]).astype(np.float32)
                sd.play(signal, samplerate=fs, blocking=True)
            except Exception:
                pass

        threading.Thread(target=_play, daemon=True).start()

    def lister_micros_disponibles(self):
        self.micros = {}
        try:
            devices = sd.query_devices()
            for idx, dev in enumerate(devices):
                if dev['max_input_channels'] > 0 and sd.query_hostapis(dev['hostapi'])['name'] == 'MME':
                    self.micros[dev['name']] = idx
        except Exception:
            pass
        return list(self.micros.keys())

    def obtenir_device_id_valide(self):
        noms = self.lister_micros_disponibles()
        if not noms:
            return None, ""
        if self.micro_sauvegarde in self.micros:
            return self.micros[self.micro_sauvegarde], self.micro_sauvegarde
        try:
            default_in = sd.default.device[0]
            for nom, idx in self.micros.items():
                if idx == default_in:
                    self.micro_sauvegarde = nom
                    self.sauvegarder_config_registre()
                    return idx, nom
        except Exception:
            pass
        premier_nom = noms[0]
        self.micro_sauvegarde = premier_nom
        self.sauvegarder_config_registre()
        return self.micros[premier_nom], premier_nom

    def charger_modele(self):
        try:
            chemin_base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
            chemin_model = os.path.join(chemin_base, "model")
            self.model = Model(chemin_model)
            self.root.after(0, self.modele_pret)
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror("Erreur Modèle", f"Impossible de charger le dossier 'model' :\n{err}"))

    def modele_pret(self):
        self.btn_capture.config(text="▶ DÉMARRER LA CAPTURE", bg="#28a745", state="normal")
        self.lbl_statut.config(text="Prêt.", fg="#28a745")

    def basculer_capture(self):
        if self.btn_capture["state"] == "disabled":
            return
        if not self.ecoute_active:
            device_id, nom_micro = self.obtenir_device_id_valide()
            if device_id is None:
                messagebox.showerror("Aucun micro", "Aucun microphone actif n'a été détecté sur cet ordinateur.")
                return
            self.ecoute_active = True
            self.btn_capture.config(text="⏹ ARRÊTER LA CAPTURE", bg="#dc3545", activebackground="#c82333")
            self.lbl_statut.config(text=f"🎤 Écoute ({nom_micro[:28]}...)", fg="#0056b3")
            threading.Thread(target=self.boucle_ecoute, args=(device_id,), daemon=True).start()
        else:
            self.ecoute_active = False
            self.btn_capture.config(text="▶ DÉMARRER LA CAPTURE", bg="#28a745", activebackground="#218838")
            self.lbl_statut.config(text="Capture arrêtée.", fg="gray")

    def callback_audio(self, indata, frames, time_info, status):
        if self.ecoute_active:
            self.q.put(bytes(indata))

    def executer_action_apres_delai(self, delai, mot_affiche):
        if delai > 0:
            self.root.after(0, lambda: self.lbl_statut.config(
                text=f"⏳ '{mot_affiche}' détecté ! Déclenchement dans {delai:.1f}s...", fg="#d35400"
            ))
            threading.Event().wait(delai)

        if self.type_action == "souris":
            if self.valeur_action == "right":
                pyautogui.rightClick()
            elif self.valeur_action == "left":
                pyautogui.leftClick()
            elif self.valeur_action == "double":
                pyautogui.doubleClick()
        elif self.type_action == "clavier":
            if isinstance(self.valeur_action, list):
                if len(self.valeur_action) == 1:
                    pyautogui.press(self.valeur_action[0])
                else:
                    pyautogui.hotkey(*self.valeur_action)

        self.root.after(0, lambda: self.lbl_statut.config(
            text=f"✅ Déclenché ('{mot_affiche}') !", fg="#28a745"
        ))

    def boucle_ecoute(self, device_id):
        try:
            variantes = MOTS_DISPONIBLES[self.mot_choisi]
            vocabulaire = json.dumps(variantes + ["[unk]"], ensure_ascii=False)
            rec = KaldiRecognizer(self.model, 16000, vocabulaire)

            while not self.q.empty():
                self.q.get()

            with sd.RawInputStream(samplerate=16000, blocksize=4000, device=device_id,
                                   dtype="int16", channels=1, callback=self.callback_audio) as stream:
                while self.ecoute_active:
                    if not stream.active:
                        raise RuntimeError("Le microphone a été déconnecté.")
                    try:
                        data = self.q.get(timeout=0.2)
                    except queue.Empty:
                        continue

                    if rec.AcceptWaveform(data):
                        resultat = json.loads(rec.Result())
                        texte = resultat.get("text", "")
                        if any(v in texte for v in variantes):
                            self.jouer_son_confirmation()
                            rec.Reset()
                            threading.Thread(
                                target=self.executer_action_apres_delai,
                                args=(self.delai_secondes, self.mot_choisi.upper()),
                                daemon=True
                            ).start()
        except Exception as e:
            err = str(e)
            self.ecoute_active = False
            self.root.after(0, lambda: self.btn_capture.config(text="▶ DÉMARRER LA CAPTURE", bg="#28a745"))
            self.root.after(0, lambda: self.lbl_statut.config(text="Erreur microphone.", fg="#dc3545"))
            self.root.after(0, lambda: messagebox.showerror("Erreur Micro", f"Le microphone a rencontré un problème :\n{err}"))

    def verifier_mise_a_jour(self, silencieux=True):
        def _tache():
            try:
                url_api = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
                req = urllib.request.Request(url_api, headers={"User-Agent": f"{APP_NAME}-Updater"})
                with urllib.request.urlopen(req, timeout=6) as resp:
                    data = json.loads(resp.read().decode("utf-8"))

                tag_distant = data.get("tag_name", "").lstrip("vV").strip()
                if not tag_distant:
                    return

                v_dist = tuple(int(x) for x in tag_distant.split("."))
                v_loc = tuple(int(x) for x in VERSION_ACTUELLE.split("."))

                if v_dist > v_loc:
                    url_exe = next(
                        (a["browser_download_url"] for a in data.get("assets", []) if a["name"].endswith(".exe")),
                        None
                    )
                    if url_exe:
                        self.root.after(0, lambda: self.proposer_mise_a_jour(tag_distant, url_exe))
                elif not silencieux:
                    self.root.after(0, lambda: messagebox.showinfo(
                        "À jour", f"Vous utilisez déjà la dernière version ({APP_NAME} v{VERSION_ACTUELLE})."
                    ))
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    if not silencieux:
                        self.root.after(0, lambda: messagebox.showinfo(
                            "À jour", "Aucune mise à jour publiée sur GitHub pour le moment."
                        ))
                elif not silencieux:
                    code = e.code
                    self.root.after(0, lambda: messagebox.showwarning(
                        "Vérification impossible", f"Erreur serveur GitHub ({code})."
                    ))
            except Exception as e:
                if not silencieux:
                    err = str(e)
                    self.root.after(0, lambda: messagebox.showwarning(
                        "Vérification impossible", f"Impossible de contacter GitHub :\n{err}"
                    ))

        threading.Thread(target=_tache, daemon=True).start()

    def proposer_mise_a_jour(self, nouvelle_version, url_exe):
        rep = messagebox.askyesno(
            "Mise à jour disponible",
            f"Une nouvelle version ({APP_NAME} v{nouvelle_version}) est disponible (actuelle : v{VERSION_ACTUELLE}).\n\n"
            "Voulez-vous la télécharger et l'installer automatiquement maintenant ?"
        )
        if rep:
            self.lbl_statut.config(text="⬇ Téléchargement de la mise à jour...", fg="#0056b3")
            threading.Thread(target=self.telecharger_et_installer, args=(url_exe,), daemon=True).start()

    def telecharger_et_installer(self, url_exe):
        try:
            chemin_temp = os.path.join(tempfile.gettempdir(), f"Setup_{APP_NAME}_Update.exe")
            urllib.request.urlretrieve(url_exe, chemin_temp)
            subprocess.Popen([chemin_temp, "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
            self.root.after(0, self.root.destroy)
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror("Erreur mise à jour", f"Échec du téléchargement :\n{err}"))
            self.root.after(0, lambda: self.lbl_statut.config(text="Échec mise à jour.", fg="#dc3545"))

    def ouvrir_parametres(self):
        if self.ecoute_active:
            messagebox.showinfo("Capture en cours", "Arrêtez la capture vocale avant de modifier les paramètres.")
            return

        win = tk.Toplevel(self.root)
        win.title(f"Paramètres - {APP_NAME}")
        win.geometry("450x420")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        win.wm_attributes("-topmost", self.toujours_premier_plan)
        self.appliquer_icone(win)

        enregistrement_touche = [False]

        frame = tk.Frame(win, padx=18, pady=12)
        frame.pack(fill="both", expand=True)

        # 1. Microphone + bouton actualiser sur la même ligne
        tk.Label(frame, text="Microphone :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        row_micro = tk.Frame(frame)
        row_micro.pack(fill="x", pady=(3, 10))

        combo_micros = ttk.Combobox(row_micro, state="readonly")
        combo_micros.pack(side="left", fill="x", expand=True)
        ToolTip(combo_micros, "Sélectionnez le microphone utilisé pour détecter le mot déclencheur")

        def actualiser_liste_micros():
            noms = self.lister_micros_disponibles()
            combo_micros["values"] = noms
            if noms:
                if self.micro_sauvegarde in noms:
                    combo_micros.set(self.micro_sauvegarde)
                else:
                    _, nom_def = self.obtenir_device_id_valide()
                    combo_micros.set(nom_def)

        def sur_select_micro(event=None):
            choisi = combo_micros.get()
            if choisi:
                self.micro_sauvegarde = choisi
                self.sauvegarder_config_registre()

        combo_micros.bind("<<ComboboxSelected>>", sur_select_micro)

        btn_refresh = tk.Button(row_micro, text="↻", font=("Segoe UI", 10, "bold"), width=3, cursor="hand2", command=actualiser_liste_micros)
        btn_refresh.pack(side="right", padx=(6, 0))
        ToolTip(btn_refresh, "Actualiser la liste des microphones détectés")
        actualiser_liste_micros()

        # 2. Mot déclencheur
        tk.Label(frame, text="Mot déclencheur :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        combo_mots = ttk.Combobox(frame, state="readonly", values=list(MOTS_DISPONIBLES.keys()))
        combo_mots.set(self.mot_choisi)
        combo_mots.pack(fill="x", pady=(3, 10))
        ToolTip(combo_mots, "Mot unique à prononcer pour déclencher l'action")

        def sur_select_mot(event=None):
            self.mot_choisi = combo_mots.get()
            self.sauvegarder_config_registre()
            self.rafraichir_resume()

        combo_mots.bind("<<ComboboxSelected>>", sur_select_mot)

        # 3. Action à déclencher
        tk.Label(frame, text="Action à déclencher :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        actions_preset = [
            "Souris : Clic Droit",
            "Souris : Clic Gauche",
            "Souris : Double-Clic Gauche",
            "Clavier : Touche Entrée",
            "Clavier : Barre Espace",
            "Clavier : Raccourci personnalisé..."
        ]
        combo_actions = ttk.Combobox(frame, state="readonly", values=actions_preset)
        combo_actions.pack(fill="x", pady=(3, 4))
        ToolTip(combo_actions, "Action souris ou clavier exécutée après détection")

        frame_bind = tk.Frame(frame, bg="#f4f4f4", bd=1, relief="solid", padx=8, pady=5)
        lbl_bind = tk.Label(frame_bind, text=f"Actif : {self.formater_action_courte()}", font=("Segoe UI", 9, "bold"), bg="#f4f4f4", fg="#0056b3")
        lbl_bind.pack(side="left")

        def activer_bind():
            enregistrement_touche[0] = True
            combo_actions.current(5)
            lbl_bind.config(text="🔴 Appuyez sur une touche ou combinaison...", fg="#dc3545")
            btn_bind.config(state="disabled")
            win.focus_force()

        btn_bind = tk.Button(frame_bind, text="⌨ Définir", font=("Segoe UI", 8, "bold"), cursor="hand2", command=activer_bind)
        btn_bind.pack(side="right")
        ToolTip(btn_bind, "Enregistrer n'importe quelle touche ou combinaison de touches")
        frame_bind.pack(fill="x", pady=(0, 10))

        # Sélection initiale de combo_actions
        if self.type_action == "souris":
            idx_map = {"right": 0, "left": 1, "double": 2}
            combo_actions.current(idx_map.get(str(self.valeur_action), 0))
        elif self.valeur_action == ["enter"]:
            combo_actions.current(3)
        elif self.valeur_action == ["space"]:
            combo_actions.current(4)
        else:
            combo_actions.current(5)

        def sur_select_action(event=None):
            choix = combo_actions.get()
            if "Clic Droit" in choix:
                self.type_action, self.valeur_action = "souris", "right"
            elif "Double-Clic" in choix:
                self.type_action, self.valeur_action = "souris", "double"
            elif "Clic Gauche" in choix:
                self.type_action, self.valeur_action = "souris", "left"
            elif "Entrée" in choix:
                self.type_action, self.valeur_action = "clavier", ["enter"]
            elif "Espace" in choix:
                self.type_action, self.valeur_action = "clavier", ["space"]
            elif "personnalisé" in choix:
                activer_bind()
                return
            lbl_bind.config(text=f"Actif : {self.formater_action_courte()}", fg="#0056b3")
            self.sauvegarder_config_registre()
            self.rafraichir_resume()

        combo_actions.bind("<<ComboboxSelected>>", sur_select_action)

        def capturer_touche(event):
            if not enregistrement_touche[0]:
                return
            if event.keysym in ("Control_L", "Control_R", "Alt_L", "Alt_R", "Shift_L", "Shift_R", "Win_L", "Win_R"):
                return
            touches = []
            if event.state & 0x0004:
                touches.append("ctrl")
            if event.state & 0x0008 or event.state & 0x20000:
                touches.append("alt")
            if event.state & 0x0001:
                touches.append("shift")
            touches.append(MAP_TOUCHES.get(event.keysym, event.keysym.lower()))
            self.type_action = "clavier"
            self.valeur_action = touches
            enregistrement_touche[0] = False
            lbl_bind.config(text=f"Actif : {self.formater_action_courte()}", fg="#0056b3")
            btn_bind.config(state="normal")
            self.sauvegarder_config_registre()
            self.rafraichir_resume()

        win.bind("<KeyPress>", capturer_touche)

        # 4. Délai + Option Premier Plan sur la même ligne
        row_opts = tk.Frame(frame)
        row_opts.pack(fill="x", pady=(2, 10))

        tk.Label(row_opts, text="Délai (sec) :", font=("Segoe UI", 9)).pack(side="left")
        var_delai = tk.StringVar(value=f"{self.delai_secondes:.1f}")

        def maj_delai():
            try:
                val = max(0.0, min(10.0, float(var_delai.get().replace(",", "."))))
                self.delai_secondes = val
                self.sauvegarder_config_registre()
                self.rafraichir_resume()
            except ValueError:
                pass

        spin_delai = tk.Spinbox(row_opts, from_=0.0, to=10.0, increment=0.5, width=5, textvariable=var_delai, command=maj_delai)
        spin_delai.pack(side="left", padx=(6, 15))
        spin_delai.bind("<Return>", lambda e: maj_delai())
        spin_delai.bind("<FocusOut>", lambda e: maj_delai())
        ToolTip(spin_delai, "Temps d'attente en secondes après le bip avant d'exécuter l'action")

        var_topmost = tk.BooleanVar(value=self.toujours_premier_plan)

        def maj_topmost():
            self.toujours_premier_plan = var_topmost.get()
            self.root.wm_attributes("-topmost", self.toujours_premier_plan)
            win.wm_attributes("-topmost", self.toujours_premier_plan)
            self.sauvegarder_config_registre()

        chk_top = tk.Checkbutton(row_opts, text="Toujours au premier plan", variable=var_topmost, font=("Segoe UI", 9), command=maj_topmost)
        chk_top.pack(side="right")
        ToolTip(chk_top, "Garde la fenêtre visible par-dessus les autres applications")

        # 5. Son de confirmation (.wav)
        tk.Label(frame, text="Son de confirmation :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        row_son = tk.Frame(frame)
        row_son.pack(fill="x", pady=(3, 12))

        nom_son_init = os.path.basename(self.fichier_son) if self.fichier_son else "Double bip intégré (défaut)"
        lbl_son = tk.Label(row_son, text=nom_son_init, font=("Segoe UI", 8), fg="#333", anchor="w")
        lbl_son.pack(side="left", fill="x", expand=True)

        def choisir_wav():
            chemin = filedialog.askopenfilename(parent=win, title="Choisir un fichier audio WAV", filetypes=[("Fichiers WAV", "*.wav")])
            if chemin:
                self.fichier_son = chemin
                lbl_son.config(text=os.path.basename(chemin))
                self.sauvegarder_config_registre()

        def reset_wav():
            self.fichier_son = ""
            lbl_son.config(text="Double bip intégré (défaut)")
            self.sauvegarder_config_registre()

        btn_test_son = tk.Button(row_son, text="▶", width=3, cursor="hand2", command=self.jouer_son_confirmation)
        btn_test_son.pack(side="right", padx=(3, 0))
        ToolTip(btn_test_son, "Écouter le son de confirmation")

        btn_reset_son = tk.Button(row_son, text="✖", width=3, cursor="hand2", command=reset_wav)
        btn_reset_son.pack(side="right", padx=(3, 0))
        ToolTip(btn_reset_son, "Revenir au double bip par défaut")

        btn_parcourir_son = tk.Button(row_son, text="📂 .wav", cursor="hand2", command=choisir_wav)
        btn_parcourir_son.pack(side="right")
        ToolTip(btn_parcourir_son, "Choisir un fichier audio .wav personnalisé")

        # Pied de fenêtre avec crédits + bouton Fermer
        footer = tk.Frame(frame)
        footer.pack(fill="x", side="bottom")

        tk.Label(footer, text=f"{APP_NAME} v{VERSION_ACTUELLE} • par {AUTEUR}", font=("Segoe UI", 8, "italic"), fg="gray").pack(side="left")
        tk.Button(footer, text="Fermer", width=12, font=("Segoe UI", 9, "bold"), command=win.destroy).pack(side="right")


if __name__ == "__main__":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{AUTEUR}.{APP_NAME}.App.{VERSION_ACTUELLE}")
    except Exception:
        pass
    root = tk.Tk()
    app = ClicVocalApp(root)
    root.mainloop()
