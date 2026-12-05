import os
import sys
import json
import queue
import threading
import wave
import winreg
import urllib.request
import urllib.error
import ssl
import subprocess
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import numpy as np
import sounddevice as sd
from vosk import Model, KaldiRecognizer
import pyautogui

VERSION_ACTUELLE = "1.6.1"
AUTEUR = "orocheco"
GITHUB_REPO = "orocheco/clic-vocal"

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


def creer_contexte_ssl():
    try:
        ctx = ssl.create_default_context()
        ctx.load_default_certs(ssl.Purpose.SERVER_AUTH)
        return ctx
    except Exception:
        return ssl._create_unverified_context()


def ouvrir_url_securisee(req, timeout=8):
    try:
        ctx = creer_contexte_ssl()
        return urllib.request.urlopen(req, timeout=timeout, context=ctx)
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(e):
            ctx_fallback = ssl._create_unverified_context()
            return urllib.request.urlopen(req, timeout=timeout, context=ctx_fallback)
        raise


class ToolTip:
    def __init__(self, widget, texte):
        self.widget = widget
        self.texte = texte
        self.tip_window = None
        self.id_after = None
        self.widget.bind("<Enter>", self.planifier)
        self.widget.bind("<Leave>", self.masquer)
        self.widget.bind("<ButtonPress>", self.masquer)

    def planifier(self, event=None):
        self.annuler()
        self.id_after = self.widget.after(450, self.afficher)

    def annuler(self):
        if self.id_after:
            self.widget.after_cancel(self.id_after)
            self.id_after = None

    def afficher(self, event=None):
        if self.tip_window or not self.texte:
            return
        x = self.widget.winfo_rootx() + 15
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self.tip_window = tw = tk.Toplevel(self.widget)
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
        self.annuler()
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None


class ClicVocalApp:
    def __init__(self, root):
        self.root = root
        self.root.title("ClicVocal")
        self.root.geometry("320x155")
        self.root.resizable(False, False)

        self.ecoute_active = False
        self.enregistrement_touche = False
        self.model = None
        self.q = queue.Queue()
        self.fenetre_params = None

        self.appliquer_icone(self.root)

        self.micro_sauvegarde = ""
        self.micro_selectionne = ""
        self.mot_selectionne = "photo"
        self.type_action = "souris"
        self.valeur_action = "right"
        self.delai_secondes = 0.0
        self.chemin_wav = ""
        self.toujours_premier_plan = True
        self.micros = {}

        self.charger_config_registre()
        self.appliquer_premier_plan()
        self.creer_menu()
        self.creer_interface_principale()
        self.charger_micros(silencieux=True)

        threading.Thread(target=self.prechauffer_audio, daemon=True).start()
        threading.Thread(target=self.charger_modele, daemon=True).start()
        self.root.after(1500, lambda: self.verifier_mise_a_jour(silencieux=True))

    def appliquer_icone(self, fenetre):
        try:
            chemin_base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
            chemin_ico = os.path.join(chemin_base, "icone.ico")
            if os.path.isfile(chemin_ico):
                fenetre.iconbitmap(chemin_ico)
        except Exception:
            pass

    def appliquer_premier_plan(self):
        try:
            self.root.attributes("-topmost", self.toujours_premier_plan)
            if self.fenetre_params and self.fenetre_params.winfo_exists():
                self.fenetre_params.attributes("-topmost", self.toujours_premier_plan)
        except Exception:
            pass

    def creer_menu(self):
        menubar = tk.Menu(self.root)
        menubar.add_command(label="⚙ Paramètres", command=self.ouvrir_parametres)
        menubar.add_command(label="🔄 Mises à jour", command=lambda: self.verifier_mise_a_jour(silencieux=False))
        self.root.config(menu=menubar)

    def creer_interface_principale(self):
        frame = tk.Frame(self.root, padx=18, pady=15)
        frame.pack(fill="both", expand=True)

        self.btn_action = tk.Button(
            frame,
            text="Chargement...",
            font=("Segoe UI", 11, "bold"),
            bg="#cccccc",
            fg="white",
            state="disabled",
            height=2,
            cursor="hand2",
            command=self.basculer_ecoute
        )
        self.btn_action.pack(fill="x", pady=(2, 8))
        ToolTip(self.btn_action, "Démarrer ou arrêter la reconnaissance vocale")

        self.lbl_resume = tk.Label(
            frame,
            text=self.generer_texte_resume(),
            font=("Segoe UI", 8),
            fg="#555555"
        )
        self.lbl_resume.pack()
        ToolTip(self.lbl_resume, "Mot déclencheur et action configurés (modifiables dans ⚙ Paramètres)")

        self.lbl_statut = tk.Label(
            frame,
            text="Initialisation du modèle vocal...",
            font=("Segoe UI", 8, "italic"),
            fg="gray"
        )
        self.lbl_statut.pack(pady=(3, 0))

    def generer_texte_resume(self):
        action_txt = self.formater_action_courte()
        delai_txt = f" (+{self.delai_secondes:.1f}s)" if self.delai_secondes > 0 else ""
        return f"Mot : {self.mot_selectionne.upper()}  |  Action : {action_txt}{delai_txt}"

    def formater_action_courte(self):
        if self.type_action == "souris":
            if isinstance(self.valeur_action, str):
                mapping = {"right": "Clic Droit", "left": "Clic Gauche", "double": "Double-Clic"}
                return mapping.get(self.valeur_action, "Clic Droit")
            return "Clic Droit"
        if isinstance(self.valeur_action, list):
            return " + ".join(str(t).upper() for t in self.valeur_action)
        return str(self.valeur_action).upper()

    # ==========================================
    # FENÊTRE DES PARAMÈTRES
    # ==========================================
    def ouvrir_parametres(self):
        if self.ecoute_active:
            messagebox.showinfo("Écoute en cours", "Arrêtez la capture avant de modifier les paramètres.")
            return

        if self.fenetre_params and self.fenetre_params.winfo_exists():
            self.fenetre_params.lift()
            return

        win = tk.Toplevel(self.root)
        self.fenetre_params = win
        win.title(f"Paramètres — ClicVocal v{VERSION_ACTUELLE}")
        win.geometry("450x440")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        if self.toujours_premier_plan:
            win.attributes("-topmost", True)
        self.appliquer_icone(win)

        container = tk.Frame(win, padx=18, pady=12)
        container.pack(fill="both", expand=True)

        # 1. Microphone + bouton actualiser sur la même ligne
        tk.Label(container, text="Microphone :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        frame_micro = tk.Frame(container)
        frame_micro.pack(fill="x", pady=(3, 10))

        self.combo_micros = ttk.Combobox(frame_micro, state="readonly")
        self.combo_micros.pack(side="left", fill="x", expand=True)
        self.combo_micros.bind("<<ComboboxSelected>>", self.sur_changement_micro)
        ToolTip(self.combo_micros, "Sélectionnez le microphone utilisé pour détecter votre voix")

        self.btn_refresh = tk.Button(
            frame_micro,
            text="↻",
            font=("Segoe UI", 11, "bold"),
            width=3,
            cursor="hand2",
            command=lambda: self.charger_micros(silencieux=False)
        )
        self.btn_refresh.pack(side="right", padx=(6, 0))
        ToolTip(self.btn_refresh, "Actualiser la liste des microphones connectés")

        # 2. Mot déclencheur
        tk.Label(container, text="Mot déclencheur :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self.combo_mots = ttk.Combobox(container, state="readonly", values=list(MOTS_DISPONIBLES.keys()))
        if self.mot_selectionne in MOTS_DISPONIBLES:
            self.combo_mots.set(self.mot_selectionne)
        else:
            self.combo_mots.current(0)
        self.combo_mots.pack(fill="x", pady=(3, 10))
        self.combo_mots.bind("<<ComboboxSelected>>", self.sur_changement_mot)
        ToolTip(self.combo_mots, "Mot unique à prononcer pour déclencher l'action")

        # 3. Action à déclencher
        tk.Label(container, text="Action à exécuter :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        actions_preset = [
            "Souris : Clic Droit",
            "Souris : Clic Gauche",
            "Souris : Double-Clic Gauche",
            "Clavier : Touche Entrée",
            "Clavier : Barre Espace",
            "Clavier : Personnalisé (Enregistrer une touche/combinaison)..."
        ]
        self.combo_actions = ttk.Combobox(container, state="readonly", values=actions_preset)
        self.combo_actions.pack(fill="x", pady=(3, 5))
        self.combo_actions.bind("<<ComboboxSelected>>", self.sur_changement_action)
        ToolTip(self.combo_actions, "Choisissez un clic souris ou une touche clavier à simuler")

        frame_bind = tk.Frame(container, bg="#f4f4f4", bd=1, relief="solid", padx=8, pady=5)
        frame_bind.pack(fill="x", pady=(0, 10))

        self.lbl_bind = tk.Label(
            frame_bind,
            text=f"Action active : {self.formater_action_courte()}",
            font=("Segoe UI", 9, "bold"),
            bg="#f4f4f4",
            fg="#0056b3"
        )
        self.lbl_bind.pack(side="left")

        self.btn_bind = tk.Button(
            frame_bind,
            text="⌨ Définir",
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
            command=self.activer_capture_touche
        )
        self.btn_bind.pack(side="right")
        ToolTip(self.btn_bind, "Cliquez puis appuyez sur la touche ou combinaison souhaitée (ex: Ctrl+S)")

        # 4. Délai avant déclenchement
        frame_delai = tk.Frame(container)
        frame_delai.pack(fill="x", pady=(2, 10))
        tk.Label(frame_delai, text="Délai avant action (secondes) :", font=("Segoe UI", 9, "bold")).pack(side="left")

        self.var_delai = tk.StringVar(value=f"{self.delai_secondes:.1f}")
        self.spin_delai = ttk.Spinbox(
            frame_delai,
            from_=0.0,
            to=10.0,
            increment=0.5,
            textvariable=self.var_delai,
            width=6,
            command=self.sur_changement_delai
        )
        self.spin_delai.pack(side="right")
        self.spin_delai.bind("<KeyRelease>", self.sur_changement_delai)
        self.spin_delai.bind("<FocusOut>", self.sur_changement_delai)
        ToolTip(self.spin_delai, "Temps d'attente en secondes entre le signal sonore et le déclenchement")

        # 5. Son de confirmation
        tk.Label(container, text="Son de confirmation :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        frame_son = tk.Frame(container)
        frame_son.pack(fill="x", pady=(3, 10))

        self.lbl_son = tk.Label(frame_son, text="Double bip intégré", font=("Segoe UI", 8), fg="#333", anchor="w")
        self.lbl_son.pack(side="left", fill="x", expand=True)

        btn_parcourir = tk.Button(frame_son, text="📂 .wav", font=("Segoe UI", 8), cursor="hand2", command=self.choisir_son_wav)
        btn_parcourir.pack(side="left", padx=2)
        ToolTip(btn_parcourir, "Sélectionner un fichier audio personnalisé au format .wav")

        btn_tester_son = tk.Button(frame_son, text="▶", font=("Segoe UI", 8), cursor="hand2", command=self.jouer_son_confirmation)
        btn_tester_son.pack(side="left", padx=2)
        ToolTip(btn_tester_son, "Écouter le son de confirmation sélectionné")

        btn_reset_son = tk.Button(frame_son, text="✖", font=("Segoe UI", 8), cursor="hand2", command=self.reinitialiser_son)
        btn_reset_son.pack(side="left", padx=2)
        ToolTip(btn_reset_son, "Revenir au double bip sonore par défaut")

        # 6. Toujours au premier plan
        self.var_topmost = tk.BooleanVar(value=self.toujours_premier_plan)
        chk_topmost = tk.Checkbutton(
            container,
            text="Garder la fenêtre toujours au premier plan",
            variable=self.var_topmost,
            font=("Segoe UI", 9),
            cursor="hand2",
            command=self.sur_changement_topmost
        )
        chk_topmost.pack(anchor="w", pady=(0, 8))
        ToolTip(chk_topmost, "Maintient ClicVocal visible par-dessus les autres fenêtres")

        # Pied de page : Auteur + bouton Fermer
        frame_footer = tk.Frame(container)
        frame_footer.pack(fill="x", side="bottom", pady=(4, 0))

        tk.Label(
            frame_footer,
            text=f"ClicVocal v{VERSION_ACTUELLE} — par {AUTEUR}",
            font=("Segoe UI", 8, "italic"),
            fg="gray"
        ).pack(side="left")

        btn_fermer = tk.Button(
            frame_footer,
            text="Fermer",
            font=("Segoe UI", 9, "bold"),
            width=12,
            cursor="hand2",
            command=self.fermer_parametres
        )
        btn_fermer.pack(side="right")

        win.bind("<KeyPress>", self.capturer_touche)
        win.protocol("WM_DELETE_WINDOW", self.fermer_parametres)

        self.charger_micros(silencieux=True)
        self.synchroniser_combo_action()
        self.mettre_a_jour_label_son()

    def fermer_parametres(self):
        self.enregistrement_touche = False
        self.sur_changement_delai()
        self.sauvegarder_config_registre()
        self.lbl_resume.config(text=self.generer_texte_resume())
        if self.fenetre_params and self.fenetre_params.winfo_exists():
            self.fenetre_params.destroy()
        self.fenetre_params = None

    def synchroniser_combo_action(self):
        if not (self.fenetre_params and self.fenetre_params.winfo_exists()):
            return
        if self.type_action == "souris":
            if self.valeur_action == "right":
                self.combo_actions.current(0)
            elif self.valeur_action == "left":
                self.combo_actions.current(1)
            elif self.valeur_action == "double":
                self.combo_actions.current(2)
        elif self.type_action == "clavier":
            if self.valeur_action == ["enter"]:
                self.combo_actions.current(3)
            elif self.valeur_action == ["space"]:
                self.combo_actions.current(4)
            else:
                self.combo_actions.current(5)

    # ==========================================
    # MISE À JOUR AUTOMATIQUE GITHUB
    # ==========================================
    def verifier_mise_a_jour(self, silencieux=True):
        def _tache():
            try:
                url_api = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
                req = urllib.request.Request(url_api, headers={"User-Agent": f"ClicVocal-{VERSION_ACTUELLE}"})
                with ouvrir_url_securisee(req, timeout=6) as resp:
                    data = json.loads(resp.read().decode("utf-8"))

                tag_distant = data.get("tag_name", "").lstrip("v")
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
                        "À jour", f"ClicVocal v{VERSION_ACTUELLE} (par {AUTEUR}) est déjà à jour."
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
        if self.ecoute_active:
            self.basculer_ecoute()
        reponse = messagebox.askyesno(
            "Mise à jour disponible",
            f"Une nouvelle version de ClicVocal (v{nouvelle_version}) est disponible.\n"
            f"Version actuelle : v{VERSION_ACTUELLE}\n\n"
            "Voulez-vous télécharger et installer la mise à jour automatiquement ?"
        )
        if reponse:
            self.lbl_statut.config(text="Téléchargement de la mise à jour...", fg="#0056b3")
            self.btn_action.config(state="disabled")
            threading.Thread(target=self.telecharger_et_installer, args=(url_exe,), daemon=True).start()

    def telecharger_et_installer(self, url_exe):
        try:
            chemin_temp = os.path.join(tempfile.gettempdir(), "Setup_ClicVocal_Update.exe")
            req = urllib.request.Request(url_exe, headers={"User-Agent": f"ClicVocal-{VERSION_ACTUELLE}"})
            with ouvrir_url_securisee(req, timeout=30) as resp, open(chemin_temp, "wb") as f_out:
                while True:
                    bloc = resp.read(65536)
                    if not bloc:
                        break
                    f_out.write(bloc)

            subprocess.Popen([chemin_temp, "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
            self.root.after(0, self.root.destroy)
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror("Erreur de mise à jour", f"Échec du téléchargement :\n{err}"))
            self.root.after(0, lambda: self.btn_action.config(state="normal"))

    # ==========================================
    # PERSISTANCE DANS LE REGISTRE WINDOWS
    # ==========================================
    def charger_config_registre(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ) as key:
                try:
                    self.micro_sauvegarde, _ = winreg.QueryValueEx(key, "micro")
                    self.micro_selectionne = self.micro_sauvegarde
                except FileNotFoundError:
                    pass
                try:
                    mot, _ = winreg.QueryValueEx(key, "mot")
                    if mot in MOTS_DISPONIBLES:
                        self.mot_selectionne = mot
                except FileNotFoundError:
                    pass
                try:
                    t_act, _ = winreg.QueryValueEx(key, "type_action")
                    v_act_str, _ = winreg.QueryValueEx(key, "valeur_action")
                    v_act = json.loads(v_act_str)
                    if t_act == "souris" and isinstance(v_act, str) and v_act in ("right", "left", "double"):
                        self.type_action = "souris"
                        self.valeur_action = v_act
                    elif t_act == "clavier" and isinstance(v_act, list) and len(v_act) > 0:
                        self.type_action = "clavier"
                        self.valeur_action = v_act
                except Exception:
                    pass
                try:
                    delai_str, _ = winreg.QueryValueEx(key, "delai")
                    self.delai_secondes = max(0.0, min(10.0, float(delai_str)))
                except Exception:
                    pass
                try:
                    wav_path, _ = winreg.QueryValueEx(key, "chemin_wav")
                    if wav_path and os.path.isfile(wav_path):
                        self.chemin_wav = wav_path
                    else:
                        self.chemin_wav = ""
                except FileNotFoundError:
                    pass
                try:
                    top_val, _ = winreg.QueryValueEx(key, "toujours_premier_plan")
                    self.toujours_premier_plan = bool(int(top_val))
                except Exception:
                    pass
        except FileNotFoundError:
            pass
        except Exception:
            pass

    def sauvegarder_config_registre(self):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
                winreg.SetValueEx(key, "micro", 0, winreg.REG_SZ, self.micro_selectionne)
                winreg.SetValueEx(key, "mot", 0, winreg.REG_SZ, self.mot_selectionne)
                winreg.SetValueEx(key, "type_action", 0, winreg.REG_SZ, self.type_action)
                winreg.SetValueEx(key, "valeur_action", 0, winreg.REG_SZ, json.dumps(self.valeur_action))
                winreg.SetValueEx(key, "delai", 0, winreg.REG_SZ, str(self.delai_secondes))
                winreg.SetValueEx(key, "chemin_wav", 0, winreg.REG_SZ, self.chemin_wav)
                winreg.SetValueEx(key, "toujours_premier_plan", 0, winreg.REG_DWORD, 1 if self.toujours_premier_plan else 0)
        except Exception:
            pass

    # ==========================================
    # GESTION DU SON
    # ==========================================
    def prechauffer_audio(self):
        try:
            silence = np.zeros(int(44100 * 0.05), dtype=np.float32)
            sd.play(silence, 44100)
            sd.wait()
        except Exception:
            pass

    def choisir_son_wav(self):
        fichier = filedialog.askopenfilename(
            parent=self.fenetre_params,
            title="Choisir un fichier audio WAV",
            filetypes=[("Fichiers audio WAV", "*.wav")]
        )
        if fichier and os.path.isfile(fichier):
            self.chemin_wav = fichier
            self.mettre_a_jour_label_son()
            self.sauvegarder_config_registre()
            self.jouer_son_confirmation()

    def reinitialiser_son(self):
        self.chemin_wav = ""
        self.mettre_a_jour_label_son()
        self.sauvegarder_config_registre()

    def mettre_a_jour_label_son(self):
        if not (self.fenetre_params and self.fenetre_params.winfo_exists()):
            return
        if self.chemin_wav and os.path.isfile(self.chemin_wav):
            nom = os.path.basename(self.chemin_wav)
            self.lbl_son.config(text=f"Fichier : {nom}", fg="#0056b3")
        else:
            self.chemin_wav = ""
            self.lbl_son.config(text="Double bip intégré", fg="#333")

    def jouer_son_confirmation(self):
        def _jouer():
            try:
                if self.chemin_wav:
                    if os.path.isfile(self.chemin_wav):
                        with wave.open(self.chemin_wav, 'rb') as wf:
                            fs = wf.getframerate()
                            n_channels = wf.getnchannels()
                            sampwidth = wf.getsampwidth()
                            raw_data = wf.readframes(wf.getnframes())

                        if sampwidth == 1:
                            audio = (np.frombuffer(raw_data, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
                        elif sampwidth == 2:
                            audio = np.frombuffer(raw_data, dtype=np.int16).astype(np.float32) / 32768.0
                        elif sampwidth == 3:
                            a = np.frombuffer(raw_data, dtype=np.uint8).reshape(-1, 3)
                            b = np.zeros((a.shape[0], 4), dtype=np.uint8)
                            b[:, 1:] = a
                            audio = b.view(np.int32).reshape(-1).astype(np.float32) / 2147483648.0
                        elif sampwidth == 4:
                            audio = np.frombuffer(raw_data, dtype=np.int32).astype(np.float32) / 2147483648.0
                        else:
                            raise ValueError("Format WAV non supporté")

                        if n_channels > 1:
                            audio = audio.reshape(-1, n_channels)
                            amorce = np.zeros((int(fs * 0.15), n_channels), dtype=np.float32)
                        else:
                            amorce = np.zeros(int(fs * 0.15), dtype=np.float32)

                        signal_final = np.concatenate([amorce, audio])
                        sd.play(signal_final, fs)
                        sd.wait()
                        return
                    else:
                        self.chemin_wav = ""
                        self.sauvegarder_config_registre()
                        self.root.after(0, self.mettre_a_jour_label_son)
                        self.root.after(0, lambda: self.lbl_statut.config(
                            text="⚠ Fichier .wav introuvable (repli bip).", fg="#d97706"
                        ))

                fs = 44100
                amorce = np.zeros(int(fs * 0.15), dtype=np.float32)
                t1 = np.linspace(0, 0.09, int(fs * 0.09), False)
                t2 = np.linspace(0, 0.13, int(fs * 0.13), False)
                bip1 = 0.45 * np.sin(2 * np.pi * 880 * t1)
                silence = np.zeros(int(fs * 0.03))
                bip2 = 0.45 * np.sin(2 * np.pi * 1320 * t2)
                signal = np.concatenate([amorce, bip1, silence, bip2]).astype(np.float32)
                sd.play(signal, fs)
                sd.wait()
            except Exception:
                pass

        threading.Thread(target=_jouer, daemon=True).start()

    # ==========================================
    # GESTION DES CONTRÔLES
    # ==========================================
    def sur_changement_micro(self, event=None):
        if self.fenetre_params and self.fenetre_params.winfo_exists():
            choisi = self.combo_micros.get()
            if choisi:
                self.micro_selectionne = choisi
                self.micro_sauvegarde = choisi
                self.sauvegarder_config_registre()

    def sur_changement_mot(self, event=None):
        if self.fenetre_params and self.fenetre_params.winfo_exists():
            self.mot_selectionne = self.combo_mots.get()
            self.sauvegarder_config_registre()
            self.lbl_resume.config(text=self.generer_texte_resume())

    def sur_changement_delai(self, event=None):
        if self.fenetre_params and self.fenetre_params.winfo_exists():
            try:
                val = float(self.var_delai.get().replace(",", "."))
                self.delai_secondes = max(0.0, min(10.0, val))
                self.sauvegarder_config_registre()
                self.lbl_resume.config(text=self.generer_texte_resume())
            except Exception:
                pass

    def sur_changement_topmost(self):
        self.toujours_premier_plan = self.var_topmost.get()
        self.appliquer_premier_plan()
        self.sauvegarder_config_registre()

    def sur_changement_action(self, event=None):
        choix = self.combo_actions.get()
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
        elif "Personnalisé" in choix:
            self.activer_capture_touche()
            return

        self.lbl_bind.config(text=f"Action active : {self.formater_action_courte()}", fg="#0056b3")
        self.sauvegarder_config_registre()
        self.lbl_resume.config(text=self.generer_texte_resume())

    def activer_capture_touche(self):
        self.enregistrement_touche = True
        self.combo_actions.current(5)
        self.lbl_bind.config(text="🔴 Appuyez sur une touche ou combinaison...", fg="#dc3545")
        self.btn_bind.config(state="disabled")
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

        self.lbl_bind.config(text=f"Action active : [{self.formater_action_courte()}]", fg="#0056b3")
        self.btn_bind.config(state="normal")
        self.sauvegarder_config_registre()
        self.lbl_resume.config(text=self.generer_texte_resume())

    def declencher_avec_delai(self, mot_reconnu):
        self.jouer_son_confirmation()

        def _executer():
            delai = self.delai_secondes
            if delai > 0:
                self.root.after(0, lambda: self.lbl_statut.config(
                    text=f"⏳ '{mot_reconnu}' détecté ({delai:.1f}s)...", fg="#d97706"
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
                if len(self.valeur_action) == 1:
                    pyautogui.press(self.valeur_action[0])
                else:
                    pyautogui.hotkey(*self.valeur_action)

            self.root.after(0, lambda: self.lbl_statut.config(
                text=f"✅ Action exécutée ('{mot_reconnu}') !", fg="#28a745"
            ))

        threading.Thread(target=_executer, daemon=True).start()

    # ==========================================
    # MICROPHONES ET RECONNAISSANCE VOCALE
    # ==========================================
    def charger_micros(self, silencieux=True):
        self.micros = {}
        try:
            sd._terminate()
            sd._initialize()
            devices = sd.query_devices()
            default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device
        except Exception:
            devices = []
            default_in = -1

        index_defaut = 0
        for idx, dev in enumerate(devices):
            if dev['max_input_channels'] > 0 and sd.query_hostapis(dev['hostapi'])['name'] == 'MME':
                nom = f"{dev['name']}"
                self.micros[nom] = idx
                if idx == default_in:
                    index_defaut = len(self.micros) - 1

        liste_noms = list(self.micros.keys())
        cible = self.micro_selectionne or self.micro_sauvegarde

        if not liste_noms:
            self.micro_selectionne = ""
            if self.fenetre_params and self.fenetre_params.winfo_exists():
                self.combo_micros['values'] = ["Aucun microphone détecté"]
                self.combo_micros.current(0)
            if not silencieux:
                messagebox.showwarning("Aucun micro", "Aucun microphone n'est détecté sur cet ordinateur.")
            return

        if cible and cible in self.micros:
            idx_final = liste_noms.index(cible)
        else:
            idx_final = index_defaut
            if cible and not silencieux:
                messagebox.showinfo("Micro remplacé", f"Le micro '{cible}' est débranché.\nBascule sur le micro par défaut.")

        self.micro_selectionne = liste_noms[idx_final]
        self.micro_sauvegarde = self.micro_selectionne
        self.sauvegarder_config_registre()

        if self.fenetre_params and self.fenetre_params.winfo_exists():
            self.combo_micros['values'] = liste_noms
            self.combo_micros.current(idx_final)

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
        self.btn_action.config(text="▶ DÉMARRER LA CAPTURE", bg="#28a745", state="normal")
        self.lbl_statut.config(text="Prêt.", fg="#28a745")

    def basculer_ecoute(self):
        if not self.ecoute_active:
            self.charger_micros(silencieux=True)
            if not self.micro_selectionne or self.micro_selectionne not in self.micros:
                messagebox.showerror("Microphone absent", "Aucun microphone valide n'est disponible.\nBranchez un micro puis ouvrez Paramètres > ↻.")
                return

            self.sauvegarder_config_registre()
            self.ecoute_active = True
            self.btn_action.config(text="⏹ ARRÊTER LA CAPTURE", bg="#dc3545")
            self.lbl_statut.config(text=f"🎤 Écoute active... Dites '{self.mot_selectionne.upper()}'", fg="#0056b3")
            threading.Thread(target=self.boucle_ecoute, daemon=True).start()
        else:
            self.ecoute_active = False
            self.btn_action.config(text="▶ DÉMARRER LA CAPTURE", bg="#28a745")
            self.lbl_statut.config(text="Capture en pause.", fg="gray")

    def callback_audio(self, indata, frames, time, status):
        if self.ecoute_active:
            self.q.put(bytes(indata))

    def boucle_ecoute(self):
        try:
            device_id = self.micros[self.micro_selectionne]
            mot_principal = self.mot_selectionne
            variantes = MOTS_DISPONIBLES[mot_principal]

            vocabulaire = json.dumps(variantes + ["[unk]"], ensure_ascii=False)
            rec = KaldiRecognizer(self.model, 16000, vocabulaire)

            while not self.q.empty():
                self.q.get()

            with sd.RawInputStream(samplerate=16000, blocksize=4000, device=device_id,
                                   dtype="int16", channels=1, callback=self.callback_audio) as stream:
                while self.ecoute_active:
                    if not stream.active:
                        raise RuntimeError("Le microphone a été déconnecté pendant la capture.")
                    try:
                        data = self.q.get(timeout=0.2)
                    except queue.Empty:
                        continue

                    if rec.AcceptWaveform(data):
                        resultat = json.loads(rec.Result())
                        texte = resultat.get("text", "")
                        if any(v in texte for v in variantes):
                            rec.Reset()
                            self.declencher_avec_delai(mot_principal.upper())
        except Exception as e:
            err = str(e)
            self.ecoute_active = False
            self.root.after(0, lambda: self.charger_micros(silencieux=True))
            self.root.after(0, lambda: messagebox.showerror("Microphone interrompu", f"La capture s'est arrêtée :\n{err}"))
            self.root.after(0, self.modele_pret)


if __name__ == "__main__":
    root = tk.Tk()
    app = ClicVocalApp(root)
    root.mainloop()
