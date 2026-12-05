import os
import sys
import json
import queue
import threading
import wave
import winreg
import urllib.request
import subprocess
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import numpy as np
import sounddevice as sd
from vosk import Model, KaldiRecognizer
import pyautogui

VERSION_ACTUELLE = "1.4.1"
GITHUB_REPO = "orocheco/isen-click-vocal"
REG_PATH = r"Software\WebAurionClicVocal"

MOTS_DISPONIBLES = {
    "photo": ["photo"],
    "isen": ["isen", "isene", "is en", "zen"],
    "sourire": ["sourire"],
    "calypso": ["calypso", "calipso", "cali pso"],
    "imothep": ["imothep", "imhotep", "immo tep"],
    "caroline": ["caroline", "caro line", "carolin"]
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
        self.tip_window = None
        self.after_id = None
        self.widget.bind("<Enter>", self.planifier)
        self.widget.bind("<Leave>", self.masquer)
        self.widget.bind("<ButtonPress>", self.masquer)

    def planifier(self, event=None):
        self.annuler()
        self.after_id = self.widget.after(450, self.afficher)

    def annuler(self):
        if self.after_id:
            self.widget.after_cancel(self.after_id)
            self.after_id = None

    def afficher(self):
        if self.tip_window or not self.texte:
            return
        x = self.widget.winfo_rootx() + 15
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_attributes("-topmost", True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(
            tw,
            text=self.texte,
            justify="left",
            background="#ffffe0",
            foreground="#222222",
            relief="solid",
            borderwidth=1,
            padx=8,
            pady=4,
            font=("Segoe UI", 8)
        )
        label.pack()

    def masquer(self, event=None):
        self.annuler()
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None


class ClicVocalApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Capture Vocale")
        self.root.geometry("300x135")
        self.root.resizable(False, False)

        self.appliquer_icone(self.root)

        self.ecoute_active = False
        self.enregistrement_touche = False
        self.model = None
        self.q = queue.Queue()
        self.fenetre_params = None
        self.micros = {}

        # Valeurs par defaut
        self.micro_sauvegarde = ""
        self.mot_sauvegarde = "photo"
        self.type_action = "souris"
        self.valeur_action = "right"
        self.delai_secondes = 0.0
        self.chemin_son_wav = ""
        self.toujours_premier_plan = True

        self.charger_config_registre()
        self.root.attributes("-topmost", self.toujours_premier_plan)

        self.creer_menu_et_interface()
        self.charger_micros(silencieux=True)

        threading.Thread(target=self.prechauffer_audio, daemon=True).start()
        threading.Thread(target=self.charger_modele, daemon=True).start()
        self.root.after(1500, lambda: self.verifier_mise_a_jour(silencieux=True))

    def appliquer_icone(self, fenetre):
        try:
            chemin_base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
            chemin_ico = os.path.join(chemin_base, "icone.ico")
            if os.path.exists(chemin_ico):
                fenetre.iconbitmap(chemin_ico)
        except Exception:
            pass

    def charger_config_registre(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ) as key:
                self.micro_sauvegarde = self._lire_reg(key, "micro", "")
                mot = self._lire_reg(key, "mot", "photo")
                if mot in MOTS_DISPONIBLES:
                    self.mot_sauvegarde = mot
                self.type_action = self._lire_reg(key, "type_action", "souris")
                val_raw = self._lire_reg(key, "valeur_action", '"right"')
                try:
                    val_parsed = json.loads(val_raw)
                except Exception:
                    val_parsed = "right"
                if self.type_action == "clavier":
                    self.valeur_action = val_parsed if isinstance(val_parsed, list) else [str(val_parsed)]
                else:
                    self.valeur_action = val_parsed if isinstance(val_parsed, str) else "right"
                try:
                    self.delai_secondes = float(self._lire_reg(key, "delai", "0.0"))
                except ValueError:
                    self.delai_secondes = 0.0
                wav = self._lire_reg(key, "son_wav", "")
                if wav and os.path.isfile(wav):
                    self.chemin_son_wav = wav
                else:
                    self.chemin_son_wav = ""
                topmost_str = self._lire_reg(key, "toujours_premier_plan", "1")
                self.toujours_premier_plan = (topmost_str == "1")
        except FileNotFoundError:
            pass
        except Exception:
            pass

    def _lire_reg(self, key, nom, defaut):
        try:
            val, _ = winreg.QueryValueEx(key, nom)
            return str(val)
        except FileNotFoundError:
            return defaut

    def sauvegarder_config_registre(self):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
                winreg.SetValueEx(key, "micro", 0, winreg.REG_SZ, self.micro_sauvegarde)
                winreg.SetValueEx(key, "mot", 0, winreg.REG_SZ, self.mot_sauvegarde)
                winreg.SetValueEx(key, "type_action", 0, winreg.REG_SZ, self.type_action)
                winreg.SetValueEx(key, "valeur_action", 0, winreg.REG_SZ, json.dumps(self.valeur_action))
                winreg.SetValueEx(key, "delai", 0, winreg.REG_SZ, str(self.delai_secondes))
                winreg.SetValueEx(key, "son_wav", 0, winreg.REG_SZ, self.chemin_son_wav)
                winreg.SetValueEx(key, "toujours_premier_plan", 0, winreg.REG_SZ, "1" if self.toujours_premier_plan else "0")
        except Exception:
            pass

    def creer_menu_et_interface(self):
        menubar = tk.Menu(self.root)
        menubar.add_command(label="⚙ Paramètres", command=self.ouvrir_parametres)
        menubar.add_command(label="🔄 Mises à jour", command=lambda: self.verifier_mise_a_jour(silencieux=False))
        self.root.config(menu=menubar)

        frame = tk.Frame(self.root, padx=16, pady=12)
        frame.pack(fill="both", expand=True)

        self.btn_capture = tk.Button(
            frame,
            text="Chargement...",
            font=("Segoe UI", 11, "bold"),
            bg="#cccccc",
            fg="white",
            state="disabled",
            height=2,
            command=self.basculer_capture
        )
        self.btn_capture.pack(fill="x", expand=True)
        ToolTip(self.btn_capture, "Démarre ou arrête l'écoute du microphone pour déclencher la capture.")

        self.lbl_resume = tk.Label(
            frame,
            text=self.formater_resume(),
            font=("Segoe UI", 8),
            fg="#555555"
        )
        self.lbl_resume.pack(pady=(6, 0))
        ToolTip(self.lbl_resume, "Configuration active (modifiable dans le menu Paramètres).")

    def formater_action_courte(self):
        if self.type_action == "souris":
            if isinstance(self.valeur_action, str):
                noms = {"right": "Clic droit", "left": "Clic gauche", "double": "Double-clic"}
                return noms.get(self.valeur_action, "Clic droit")
            return "Clic droit"
        if isinstance(self.valeur_action, list):
            return "+".join(t.upper() for t in self.valeur_action)
        return str(self.valeur_action).upper()

    def formater_resume(self):
        return f"Mot : '{self.mot_sauvegarde.upper()}'  |  Action : {self.formater_action_courte()}"

    def rafraichir_resume(self):
        self.lbl_resume.config(text=self.formater_resume())

    def verifier_mise_a_jour(self, silencieux=True):
        if "votre-compte" in GITHUB_REPO:
            if not silencieux:
                msg_cfg = (
                    f"Version actuelle : v{VERSION_ACTUELLE}\n\n"
                    "Renseignez votre dépôt GitHub dans la variable GITHUB_REPO du script "
                    "pour activer les mises à jour automatiques."
                )
                messagebox.showinfo("Configuration GitHub requise", msg_cfg)
            return

        def _tache():
            try:
                url_api = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
                req = urllib.request.Request(url_api, headers={"User-Agent": "DeclencheurVocal-Updater"})
                with urllib.request.urlopen(req, timeout=6) as resp:
                    data = json.loads(resp.read().decode("utf-8"))

                tag_distant = data.get("tag_name", "").lstrip("vV").strip()
                if not tag_distant:
                    return

                v_dist = tuple(int(x) for x in tag_distant.split("."))
                v_loc = tuple(int(x) for x in VERSION_ACTUELLE.split("."))

                if v_dist > v_loc:
                    url_exe = next(
                        (a["browser_download_url"] for a in data.get("assets", []) if a["name"].lower().endswith(".exe")),
                        None
                    )
                    if url_exe:
                        self.root.after(0, lambda: self.proposer_mise_a_jour(tag_distant, url_exe))
                elif not silencieux:
                    self.root.after(0, lambda: messagebox.showinfo(
                        "À jour", f"Vous utilisez déjà la dernière version (v{VERSION_ACTUELLE})."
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
        msg = (
            f"Une nouvelle version (v{nouvelle_version}) est disponible "
            f"(version actuelle : v{VERSION_ACTUELLE}).\n\n"
            "Voulez-vous la télécharger et l'installer automatiquement maintenant ?"
        )
        if messagebox.askyesno("Mise à jour disponible", msg):
            self.btn_capture.config(text="Mise à jour en cours...", state="disabled", bg="#0056b3")
            threading.Thread(target=self.telecharger_et_installer, args=(url_exe,), daemon=True).start()

    def telecharger_et_installer(self, url_exe):
        try:
            chemin_temp = os.path.join(tempfile.gettempdir(), "Setup_DeclencheurVocal_Update.exe")
            urllib.request.urlretrieve(url_exe, chemin_temp)
            subprocess.Popen([chemin_temp, "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
            self.root.after(0, self.root.destroy)
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror("Erreur de mise à jour", f"Échec du téléchargement :\n{err}"))
            self.root.after(0, self.modele_pret)

    def ouvrir_parametres(self):
        if self.fenetre_params and tk.Toplevel.winfo_exists(self.fenetre_params):
            self.fenetre_params.focus_force()
            return

        win = tk.Toplevel(self.root)
        self.fenetre_params = win
        win.title(f"Paramètres (v{VERSION_ACTUELLE})")
        win.geometry("430x445")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        win.attributes("-topmost", True)
        self.appliquer_icone(win)

        frame = tk.Frame(win, padx=18, pady=14)
        frame.pack(fill="both", expand=True)

        # 1. Microphone + bouton refresh sur la meme ligne
        tk.Label(frame, text="Microphone :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        row_micro = tk.Frame(frame)
        row_micro.pack(fill="x", pady=(3, 10))

        self.combo_micros = ttk.Combobox(row_micro, state="readonly")
        self.combo_micros.pack(side="left", fill="x", expand=True)
        self.combo_micros.bind("<<ComboboxSelected>>", self.sur_changement_micro)
        ToolTip(self.combo_micros, "Sélectionnez le microphone utilisé pour détecter votre voix.")

        self.btn_refresh = tk.Button(
            row_micro,
            text="↻",
            font=("Segoe UI", 11, "bold"),
            width=3,
            command=lambda: self.charger_micros(silencieux=False)
        )
        self.btn_refresh.pack(side="left", padx=(6, 0))
        ToolTip(self.btn_refresh, "Actualiser la liste des microphones connectés.")

        self.charger_micros(silencieux=True)

        # 2. Mot declencheur
        tk.Label(frame, text="Mot déclencheur :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self.combo_mots = ttk.Combobox(frame, state="readonly", values=list(MOTS_DISPONIBLES.keys()))
        self.combo_mots.set(self.mot_sauvegarde)
        self.combo_mots.pack(fill="x", pady=(3, 10))
        self.combo_mots.bind("<<ComboboxSelected>>", self.sur_changement_mot)
        ToolTip(self.combo_mots, "Mot unique à prononcer pour déclencher l'action.")

        # 3. Action a realiser
        tk.Label(frame, text="Action à réaliser :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        actions_preset = [
            "Souris : Clic Droit (WebAurion)",
            "Souris : Clic Gauche",
            "Souris : Double-Clic Gauche",
            "Clavier : Touche Entrée",
            "Clavier : Barre Espace",
            "Clavier : Personnalisé (Touche ou combinaison)..."
        ]
        self.combo_actions = ttk.Combobox(frame, state="readonly", values=actions_preset)
        self.combo_actions.pack(fill="x", pady=(3, 5))
        self.combo_actions.bind("<<ComboboxSelected>>", self.sur_changement_action)
        ToolTip(self.combo_actions, "Action souris ou raccourci clavier simulé lorsque le mot est reconnu.")

        row_bind = tk.Frame(frame, bg="#f2f2f2", bd=1, relief="solid", padx=8, pady=5)
        row_bind.pack(fill="x", pady=(0, 10))
        self.lbl_bind = tk.Label(row_bind, text="", font=("Segoe UI", 8, "bold"), bg="#f2f2f2", fg="#333333")
        self.lbl_bind.pack(side="left")

        self.btn_bind = tk.Button(row_bind, text="⌨ Définir", font=("Segoe UI", 8, "bold"), command=self.activer_capture_touche)
        self.btn_bind.pack(side="right")
        ToolTip(self.btn_bind, "Cliquez puis appuyez sur n'importe quelle touche ou combinaison (ex: Ctrl+S).")

        self.synchroniser_affichage_action()

        # 4. Delai avant declenchement
        row_delai = tk.Frame(frame)
        row_delai.pack(fill="x", pady=(2, 10))
        lbl_delai = tk.Label(row_delai, text="Délai avant action (sec) :", font=("Segoe UI", 9, "bold"))
        lbl_delai.pack(side="left")
        ToolTip(lbl_delai, "Temps d'attente entre le bip sonore et l'exécution du clic/raccourci.")

        self.var_delai = tk.DoubleVar(value=self.delai_secondes)
        self.spin_delai = tk.Spinbox(
            row_delai, from_=0.0, to=5.0, increment=0.5, format="%.1f",
            textvariable=self.var_delai, width=6, command=self.sur_changement_delai
        )
        self.spin_delai.pack(side="right")
        self.spin_delai.bind("<KeyRelease>", self.sur_changement_delai)
        self.spin_delai.bind("<FocusOut>", self.sur_changement_delai)
        ToolTip(self.spin_delai, "Choisissez un délai de 0.0 à 5.0 secondes (par pas de 0.5 s).")

        # 5. Son de confirmation
        tk.Label(frame, text="Son de confirmation (.wav) :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        row_son = tk.Frame(frame)
        row_son.pack(fill="x", pady=(3, 10))

        nom_son = os.path.basename(self.chemin_son_wav) if self.chemin_son_wav else "Double bip intégré"
        self.lbl_son = tk.Label(row_son, text=nom_son, font=("Segoe UI", 8), fg="#333333", anchor="w")
        self.lbl_son.pack(side="left", fill="x", expand=True)
        ToolTip(self.lbl_son, "Fichier audio .wav joué dès que le mot déclencheur est reconnu.")

        btn_parcourir = tk.Button(row_son, text="📂", width=3, command=self.choisir_fichier_wav)
        btn_parcourir.pack(side="left", padx=2)
        ToolTip(btn_parcourir, "Parcourir votre ordinateur pour choisir un fichier son (.wav).")

        btn_tester = tk.Button(row_son, text="▶", width=3, command=self.jouer_son_confirmation)
        btn_tester.pack(side="left", padx=2)
        ToolTip(btn_tester, "Tester immédiatement le son de confirmation.")

        btn_reset_son = tk.Button(row_son, text="✖", width=3, command=self.reinitialiser_son)
        btn_reset_son.pack(side="left", padx=(2, 0))
        ToolTip(btn_reset_son, "Revenir au double bip sonore intégré par défaut.")

        # 6. Option Toujours au premier plan
        self.var_topmost = tk.BooleanVar(value=self.toujours_premier_plan)
        chk_topmost = tk.Checkbutton(
            frame,
            text="Garder la fenêtre toujours au premier plan",
            variable=self.var_topmost,
            font=("Segoe UI", 9),
            command=self.sur_changement_topmost
        )
        chk_topmost.pack(anchor="w", pady=(0, 10))
        ToolTip(chk_topmost, "Maintient le bouton de capture visible par-dessus WebAurion et les autres fenêtres.")

        # Bouton Fermer
        btn_fermer = tk.Button(frame, text="Fermer", font=("Segoe UI", 9, "bold"), width=14, command=self.fermer_parametres)
        btn_fermer.pack(pady=(2, 0))
        ToolTip(btn_fermer, "Enregistrer et revenir à la fenêtre principale.")

        win.bind("<KeyPress>", self.capturer_touche)
        win.protocol("WM_DELETE_WINDOW", self.fermer_parametres)

    def fermer_parametres(self):
        self.enregistrement_touche = False
        if self.fenetre_params and tk.Toplevel.winfo_exists(self.fenetre_params):
            self.fenetre_params.destroy()
        self.fenetre_params = None

    def sur_changement_topmost(self):
        self.toujours_premier_plan = self.var_topmost.get()
        self.root.attributes("-topmost", self.toujours_premier_plan)
        self.sauvegarder_config_registre()

    def sur_changement_micro(self, event=None):
        if hasattr(self, "combo_micros") and self.combo_micros.winfo_exists():
            choisi = self.combo_micros.get()
            if choisi in self.micros:
                self.micro_sauvegarde = choisi
                self.sauvegarder_config_registre()

    def sur_changement_mot(self, event=None):
        self.mot_sauvegarde = self.combo_mots.get()
        self.sauvegarder_config_registre()
        self.rafraichir_resume()

    def sur_changement_delai(self, event=None):
        try:
            val = float(self.spin_delai.get())
            if 0.0 <= val <= 10.0:
                self.delai_secondes = val
                self.sauvegarder_config_registre()
        except ValueError:
            pass

    def synchroniser_affichage_action(self):
        if self.type_action == "souris":
            if self.valeur_action == "right":
                self.combo_actions.current(0)
                self.lbl_bind.config(text="Action active : Clic Droit")
            elif self.valeur_action == "left":
                self.combo_actions.current(1)
                self.lbl_bind.config(text="Action active : Clic Gauche")
            elif self.valeur_action == "double":
                self.combo_actions.current(2)
                self.lbl_bind.config(text="Action active : Double-Clic Gauche")
        elif self.type_action == "clavier":
            if self.valeur_action == ["enter"]:
                self.combo_actions.current(3)
                self.lbl_bind.config(text="Action active : Touche [ENTER]")
            elif self.valeur_action == ["space"]:
                self.combo_actions.current(4)
                self.lbl_bind.config(text="Action active : Touche [SPACE]")
            else:
                self.combo_actions.current(5)
                affichage = " + ".join(t.upper() for t in self.valeur_action)
                self.lbl_bind.config(text=f"Action active : [{affichage}]")

    def sur_changement_action(self, event=None):
        choix = self.combo_actions.get()
        if "Clic Droit" in choix:
            self.type_action, self.valeur_action = "souris", "right"
            self.lbl_bind.config(text="Action active : Clic Droit", fg="#333333")
        elif "Double-Clic" in choix:
            self.type_action, self.valeur_action = "souris", "double"
            self.lbl_bind.config(text="Action active : Double-Clic Gauche", fg="#333333")
        elif "Clic Gauche" in choix:
            self.type_action, self.valeur_action = "souris", "left"
            self.lbl_bind.config(text="Action active : Clic Gauche", fg="#333333")
        elif "Entrée" in choix:
            self.type_action, self.valeur_action = "clavier", ["enter"]
            self.lbl_bind.config(text="Action active : Touche [ENTER]", fg="#333333")
        elif "Espace" in choix:
            self.type_action, self.valeur_action = "clavier", ["space"]
            self.lbl_bind.config(text="Action active : Touche [SPACE]", fg="#333333")
        elif "Personnalisé" in choix:
            self.activer_capture_touche()
            return
        self.sauvegarder_config_registre()
        self.rafraichir_resume()

    def activer_capture_touche(self):
        self.enregistrement_touche = True
        self.combo_actions.current(5)
        self.lbl_bind.config(text="🔴 Appuyez sur une touche ou combinaison...", fg="#dc3545")
        self.btn_bind.config(state="disabled")
        if self.fenetre_params:
            self.fenetre_params.focus_force()

    def capturer_touche(self, event):
        if not self.enregistrement_touche:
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

        touche_principale = MAP_TOUCHES.get(event.keysym, event.keysym.lower())
        touches.append(touche_principale)

        self.type_action = "clavier"
        self.valeur_action = touches
        self.enregistrement_touche = False

        affichage = " + ".join(t.upper() for t in touches)
        self.lbl_bind.config(text=f"Action active : [{affichage}]", fg="#0056b3")
        self.btn_bind.config(state="normal")
        self.sauvegarder_config_registre()
        self.rafraichir_resume()

    def choisir_fichier_wav(self):
        fichier = filedialog.askopenfilename(
            parent=self.fenetre_params,
            title="Choisir un fichier audio (.wav)",
            filetypes=[("Fichiers audio WAV", "*.wav")]
        )
        if fichier and os.path.isfile(fichier):
            self.chemin_son_wav = fichier
            self.lbl_son.config(text=os.path.basename(fichier))
            self.sauvegarder_config_registre()
            self.jouer_son_confirmation()

    def reinitialiser_son(self):
        self.chemin_son_wav = ""
        self.lbl_son.config(text="Double bip intégré")
        self.sauvegarder_config_registre()
        self.jouer_son_confirmation()

    def prechauffer_audio(self):
        try:
            silence = np.zeros(int(44100 * 0.05), dtype=np.float32)
            sd.play(silence, samplerate=44100)
            sd.wait()
        except Exception:
            pass

    def _generer_bip_integre(self):
        fs = 44100
        silence_amorce = np.zeros(int(fs * 0.15), dtype=np.float32)
        t1 = np.linspace(0, 0.08, int(fs * 0.08), False)
        t2 = np.linspace(0, 0.12, int(fs * 0.12), False)
        silence = np.zeros(int(fs * 0.03), dtype=np.float32)
        note1 = 0.35 * np.sin(2 * np.pi * 880 * t1)
        note2 = 0.35 * np.sin(2 * np.pi * 1320 * t2)
        audio = np.concatenate([silence_amorce, note1, silence, note2]).astype(np.float32)
        sd.play(audio, samplerate=fs)
        sd.wait()

    def jouer_son_confirmation(self):
        def _lecture():
            if self.chemin_son_wav and os.path.isfile(self.chemin_son_wav):
                try:
                    with wave.open(self.chemin_son_wav, "rb") as wf:
                        fs = wf.getframerate()
                        canaux = wf.getnchannels()
                        largeur = wf.getsampwidth()
                        brut = wf.readframes(wf.getnframes())

                    if largeur == 1:
                        data = (np.frombuffer(brut, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
                    elif largeur == 2:
                        data = np.frombuffer(brut, dtype=np.int16).astype(np.float32) / 32768.0
                    elif largeur == 4:
                        data = np.frombuffer(brut, dtype=np.int32).astype(np.float32) / 2147483648.0
                    else:
                        raise ValueError("Format WAV non supporté")

                    if canaux > 1:
                        data = data.reshape(-1, canaux)
                        amorce = np.zeros((int(fs * 0.15), canaux), dtype=np.float32)
                    else:
                        amorce = np.zeros(int(fs * 0.15), dtype=np.float32)

                    data = np.concatenate([amorce, data])
                    sd.play(data, samplerate=fs)
                    sd.wait()
                    return
                except Exception:
                    pass

            if self.chemin_son_wav and not os.path.isfile(self.chemin_son_wav):
                self.chemin_son_wav = ""
                self.sauvegarder_config_registre()
                if self.fenetre_params and tk.Toplevel.winfo_exists(self.fenetre_params):
                    self.root.after(0, lambda: self.lbl_son.config(text="Double bip intégré"))

            try:
                self._generer_bip_integre()
            except Exception:
                pass

        threading.Thread(target=_lecture, daemon=True).start()

    def executer_action(self):
        if self.type_action == "souris":
            if self.valeur_action == "right":
                pyautogui.rightClick()
            elif self.valeur_action == "left":
                pyautogui.leftClick()
            elif self.valeur_action == "double":
                pyautogui.doubleClick()
        elif self.type_action == "clavier":
            if len(self.valeur_action) == 1:
                pyautogui.press(self.valeur_action[0])
            else:
                pyautogui.hotkey(*self.valeur_action)

    def declencher_sequence(self):
        self.jouer_son_confirmation()

        def _sequence():
            if self.delai_secondes > 0:
                threading.Event().wait(self.delai_secondes)
            self.executer_action()

        threading.Thread(target=_sequence, daemon=True).start()

    def charger_micros(self, silencieux=True):
        selection_precedente = self.micro_sauvegarde
        if hasattr(self, "combo_micros") and self.combo_micros.winfo_exists():
            actuel = self.combo_micros.get()
            if actuel:
                selection_precedente = actuel

        self.micros = {}
        try:
            devices = sd.query_devices()
            default_in = sd.default.device[0]
        except Exception:
            devices = []
            default_in = -1

        index_defaut = 0
        for idx, dev in enumerate(devices):
            try:
                if dev["max_input_channels"] > 0 and sd.query_hostapis(dev["hostapi"])["name"] == "MME":
                    nom = f"{dev['name']}"
                    self.micros[nom] = idx
                    if idx == default_in:
                        index_defaut = len(self.micros) - 1
            except Exception:
                continue

        liste_noms = list(self.micros.keys())
        if not liste_noms:
            self.micro_sauvegarde = ""
            if hasattr(self, "combo_micros") and self.combo_micros.winfo_exists():
                self.combo_micros["values"] = []
                self.combo_micros.set("")
            return

        if selection_precedente in liste_noms:
            index_choisi = liste_noms.index(selection_precedente)
        else:
            index_choisi = index_defaut
            self.micro_sauvegarde = liste_noms[index_choisi]
            self.sauvegarder_config_registre()

        if hasattr(self, "combo_micros") and self.combo_micros.winfo_exists():
            self.combo_micros["values"] = liste_noms
            self.combo_micros.current(index_choisi)

    def charger_modele(self):
        try:
            chemin_base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
            chemin_model = os.path.join(chemin_base, "model")
            self.model = Model(chemin_model)
            self.root.after(0, self.modele_pret)
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror("Erreur Modèle", f"Impossible de charger le dossier 'model' :\n{err}"))

    def modele_pret(self):
        self.btn_capture.config(text="▶ DÉMARRER LA CAPTURE", bg="#28a745", state="normal")

    def basculer_capture(self):
        if not self.ecoute_active:
            self.charger_micros(silencieux=True)
            if not self.micros or self.micro_sauvegarde not in self.micros:
                messagebox.showerror("Aucun microphone", "Aucun microphone détecté. Branchez un micro et vérifiez les Paramètres.")
                return

            self.ecoute_active = True
            self.btn_capture.config(text="⏹ ARRÊTER LA CAPTURE", bg="#dc3545")
            threading.Thread(target=self.boucle_ecoute, daemon=True).start()
        else:
            self.ecoute_active = False
            self.btn_capture.config(text="▶ DÉMARRER LA CAPTURE", bg="#28a745")

    def callback_audio(self, indata, frames, time, status):
        if self.ecoute_active:
            self.q.put(bytes(indata))

    def boucle_ecoute(self):
        try:
            device_id = self.micros[self.micro_sauvegarde]
            mot_principal = self.mot_sauvegarde
            variantes = MOTS_DISPONIBLES[mot_principal]

            vocabulaire = json.dumps(variantes + ["[unk]"], ensure_ascii=False)
            rec = KaldiRecognizer(self.model, 16000, vocabulaire)

            while not self.q.empty():
                self.q.get()

            with sd.RawInputStream(
                samplerate=16000, blocksize=4000, device=device_id,
                dtype="int16", channels=1, callback=self.callback_audio
            ) as stream:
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
                            rec.Reset()
                            self.declencher_sequence()
        except Exception as e:
            self.ecoute_active = False
            err = str(e)
            self.root.after(0, self.modele_pret)
            self.root.after(0, lambda: messagebox.showwarning("Microphone interrompu", f"L'écoute s'est arrêtée :\n{err}"))


if __name__ == "__main__":
    root = tk.Tk()
    app = ClicVocalApp(root)
    root.mainloop()
