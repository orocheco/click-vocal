import os
import sys
import ssl
import json
import wave
import queue
import winreg
import tempfile
import threading
import subprocess
import urllib.request
import urllib.error
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import numpy as np
import sounddevice as sd
from vosk import Model, KaldiRecognizer
import pyautogui

try:
    import pystray
    from PIL import Image, ImageDraw
    TRAY_DISPONIBLE = True
except ImportError:
    TRAY_DISPONIBLE = False

VERSION_ACTUELLE = "1.7.0"
AUTEUR = "orocheco"
GITHUB_REPO = "orocheco/clic-vocal"
REG_PATH = r"Software\ClicVocal"
REG_RUN_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_RUN_NAME = "ClicVocal"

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
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tipwindow = None
        self.id_after = None
        widget.bind("<Enter>", self.planifier, add="+")
        widget.bind("<Leave>", self.masquer, add="+")
        widget.bind("<ButtonPress>", self.masquer, add="+")

    def planifier(self, event=None):
        self.annuler()
        self.id_after = self.widget.after(450, self.afficher)

    def annuler(self):
        if self.id_after:
            self.widget.after_cancel(self.id_after)
            self.id_after = None

    def afficher(self):
        if self.tipwindow or not self.text:
            return
        x = self.widget.winfo_rootx() + 15
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tipwindow = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_attributes("-topmost", True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(
            tw,
            text=self.text,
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
        if self.tipwindow:
            self.tipwindow.destroy()
            self.tipwindow = None


class ClicVocalApp:
    def __init__(self, root):
        self.root = root
        self.root.title("ClicVocal")
        self.root.geometry("380x215")
        self.root.resizable(False, False)

        self.chemin_base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
        self.appliquer_icone(self.root)

        self.ecoute_active = False
        self.enregistrement_touche = False
        self.ciblage_actif = False
        self.fenetre_params = None
        self.model = None
        self.q = queue.Queue()
        self.tray_icon = None

        # Vu-mètre audio
        self.vumetre_stream = None
        self.niveau_audio = 0.0
        self.vumetre_job = None

        # Paramètres par défaut
        self.micro_sauvegarde = ""
        self.mot_sauvegarde = "photo"
        self.type_action = "souris"
        self.valeur_action = "right"
        self.delai_secondes = 0.0
        self.fichier_son = ""
        self.toujours_premier_plan = True
        self.utiliser_position_fixe = False
        self.pos_x = 0
        self.pos_y = 0

        self.micros = {}
        self.charger_config_registre()
        self.appliquer_premier_plan()
        self.charger_micros(silencieux=True)

        self.creer_interface_principale()

        # Intercepte le bouton Réduire natif (_) de la fenêtre Windows
        self.root.bind("<Unmap>", self.sur_reduction_fenetre)
        # Intercepte la fermeture (X) pour quitter proprement
        self.root.protocol("WM_DELETE_WINDOW", self.quitter_application)

        if TRAY_DISPONIBLE:
            self.demarrer_tray()

        threading.Thread(target=self.prechauffer_audio, daemon=True).start()
        threading.Thread(target=self.charger_modele, daemon=True).start()
        self.root.after(2000, lambda: self.verifier_mise_a_jour(silencieux=True))

    def appliquer_icone(self, fenetre):
        chemin_ico = os.path.join(self.chemin_base, "icone.ico")
        if os.path.exists(chemin_ico):
            try:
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

    # --- GESTION DU REGISTRE WINDOWS ---
    def charger_config_registre(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ) as key:
                self.micro_sauvegarde = self._lire_reg(key, "micro", "")
                mot = self._lire_reg(key, "mot", "photo")
                self.mot_sauvegarde = mot if mot in MOTS_DISPONIBLES else "photo"
                self.type_action = self._lire_reg(key, "type_action", "souris")

                val_raw = self._lire_reg(key, "valeur_action", '"right"')
                try:
                    val_dec = json.loads(val_raw)
                except Exception:
                    val_dec = val_raw

                if self.type_action == "souris":
                    self.valeur_action = val_dec if isinstance(val_dec, str) and val_dec in ("right", "left", "double") else "right"
                else:
                    if isinstance(val_dec, list) and val_dec:
                        self.valeur_action = [str(k) for k in val_dec]
                    elif isinstance(val_dec, str) and val_dec:
                        self.valeur_action = [val_dec]
                    else:
                        self.type_action = "souris"
                        self.valeur_action = "right"

                try:
                    self.delai_secondes = float(self._lire_reg(key, "delai", "0.0"))
                except ValueError:
                    self.delai_secondes = 0.0

                self.fichier_son = self._lire_reg(key, "fichier_son", "")
                self.toujours_premier_plan = self._lire_reg(key, "toujours_premier_plan", "1") == "1"
                self.utiliser_position_fixe = self._lire_reg(key, "utiliser_position_fixe", "0") == "1"
                try:
                    self.pos_x = int(self._lire_reg(key, "pos_x", "0"))
                    self.pos_y = int(self._lire_reg(key, "pos_y", "0"))
                except ValueError:
                    self.pos_x, self.pos_y = 0, 0
        except FileNotFoundError:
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
                winreg.SetValueEx(key, "fichier_son", 0, winreg.REG_SZ, self.fichier_son)
                winreg.SetValueEx(key, "toujours_premier_plan", 0, winreg.REG_SZ, "1" if self.toujours_premier_plan else "0")
                winreg.SetValueEx(key, "utiliser_position_fixe", 0, winreg.REG_SZ, "1" if self.utiliser_position_fixe else "0")
                winreg.SetValueEx(key, "pos_x", 0, winreg.REG_SZ, str(self.pos_x))
                winreg.SetValueEx(key, "pos_y", 0, winreg.REG_SZ, str(self.pos_y))
        except Exception:
            pass

    # --- LANCEMENT AU DÉMARRAGE DE WINDOWS ---
    def est_au_demarrage_windows(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_PATH, 0, winreg.KEY_READ) as key:
                winreg.QueryValueEx(key, APP_RUN_NAME)
                return True
        except FileNotFoundError:
            return False

    def definir_demarrage_windows(self, activer):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_RUN_PATH) as key:
                if activer:
                    if getattr(sys, 'frozen', False):
                        cmd = f'"{sys.executable}"'
                    else:
                        cmd = f'"{sys.executable}" "{os.path.abspath(__file__)}"'
                    winreg.SetValueEx(key, APP_RUN_NAME, 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(key, APP_RUN_NAME)
                    except FileNotFoundError:
                        pass
        except Exception as e:
            messagebox.showerror("Erreur Démarrage", f"Impossible de modifier le démarrage Windows :\n{e}")

    # --- ZONE DE NOTIFICATION (SYSTEM TRAY) ---
    def creer_image_tray(self, actif=False):
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        couleur_fond = (40, 167, 69, 255) if actif else (108, 117, 125, 255)
        draw.ellipse((4, 4, 60, 60), fill=couleur_fond)
        draw.rounded_rectangle((25, 14, 39, 36), radius=7, fill=(255, 255, 255, 255))
        draw.arc((19, 22, 45, 44), start=0, end=180, fill=(255, 255, 255, 255), width=3)
        draw.line((32, 44, 32, 51), fill=(255, 255, 255, 255), width=3)
        draw.line((24, 51, 40, 51), fill=(255, 255, 255, 255), width=3)
        return img

    def demarrer_tray(self):
        menu = pystray.Menu(
            pystray.MenuItem("Afficher ClicVocal", self.restaurer_fenetre, default=True),
            pystray.MenuItem(
                lambda item: "⏹ Arrêter la capture" if self.ecoute_active else "▶ Démarrer la capture",
                lambda icon, item: self.root.after(0, self.basculer_ecoute)
            ),
            pystray.MenuItem("⚙ Paramètres", lambda icon, item: self.root.after(0, self.ouvrir_parametres)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quitter", lambda icon, item: self.root.after(0, self.quitter_application))
        )
        self.tray_icon = pystray.Icon("ClicVocal", self.creer_image_tray(False), "ClicVocal (En pause)", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def mettre_a_jour_tray(self):
        if self.tray_icon:
            self.tray_icon.icon = self.creer_image_tray(self.ecoute_active)
            etat = f"Écoute active ('{self.mot_sauvegarde.upper()}')" if self.ecoute_active else "En pause"
            self.tray_icon.title = f"ClicVocal - {etat}"

    def sur_reduction_fenetre(self, event):
        # Déclenché uniquement quand l'utilisateur clique sur le bouton Réduire (_) de Windows
        if event.widget is self.root and self.root.state() == "iconic" and TRAY_DISPONIBLE:
            self.root.after(10, self.root.withdraw)

    def restaurer_fenetre(self, icon=None, item=None):
        def _restaurer():
            self.root.deiconify()
            self.root.state("normal")
            self.root.lift()
            self.root.focus_force()
            self.appliquer_premier_plan()
        self.root.after(0, _restaurer)

    def quitter_application(self):
        self.ecoute_active = False
        self.arreter_vumetre()
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.root.destroy()

    # --- INTERFACE PRINCIPALE ÉPURÉE ---
    def creer_interface_principale(self):
        menubar = tk.Menu(self.root)
        menubar.add_command(label="⚙ Paramètres", command=self.ouvrir_parametres)
        self.root.config(menu=menubar)

        frame = tk.Frame(self.root, padx=20, pady=15)
        frame.pack(fill="both", expand=True)

        self.btn_action = tk.Button(
            frame,
            text="Chargement du modèle...",
            font=("Segoe UI", 12, "bold"),
            bg="#cccccc",
            fg="white",
            state="disabled",
            height=2,
            width=28,
            cursor="hand2",
            command=self.basculer_ecoute
        )
        self.btn_action.pack(expand=True, pady=(4, 6))
        ToolTip(self.btn_action, "Cliquez pour démarrer ou arrêter la détection vocale.")

        # Zone de statut en direct (affiche la confirmation quand le mot est détecté)
        self.lbl_statut = tk.Label(
            frame,
            text="Initialisation du moteur vocal...",
            font=("Segoe UI", 9, "bold"),
            fg="#666666"
        )
        self.lbl_statut.pack(pady=(2, 4))

        self.lbl_resume = tk.Label(
            frame,
            text=self.obtenir_texte_resume(),
            font=("Segoe UI", 8),
            fg="#666666"
        )
        self.lbl_resume.pack(pady=(0, 2))
        ToolTip(self.lbl_resume, "Mot déclencheur et action configurés (modifiables dans ⚙ Paramètres).")

    def obtenir_texte_resume(self):
        action_txt = self.formater_action_courte()
        pos_txt = f" @ ({self.pos_x},{self.pos_y})" if (self.type_action == "souris" and self.utiliser_position_fixe) else ""
        delai_txt = f" • Délai {self.delai_secondes:g}s" if self.delai_secondes > 0 else ""
        return f"Mot : « {self.mot_sauvegarde.upper()} »  →  {action_txt}{pos_txt}{delai_txt}"

    def formater_action_courte(self):
        if self.type_action == "souris" and isinstance(self.valeur_action, str):
            noms = {"right": "Clic Droit", "left": "Clic Gauche", "double": "Double-Clic"}
            return noms.get(self.valeur_action, "Clic Droit")
        if isinstance(self.valeur_action, list):
            return " + ".join(t.upper() for t in self.valeur_action)
        return str(self.valeur_action).upper()

    # --- FENÊTRE DE PARAMÈTRES ---
    def ouvrir_parametres(self):
        if self.ecoute_active:
            messagebox.showinfo("Écoute en cours", "Arrêtez la capture avant de modifier les paramètres.")
            return

        if self.fenetre_params and self.fenetre_params.winfo_exists():
            self.fenetre_params.lift()
            return

        win = tk.Toplevel(self.root)
        win.title("Paramètres - ClicVocal")
        win.geometry("475x615")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        if self.toujours_premier_plan:
            win.attributes("-topmost", True)
        self.appliquer_icone(win)
        self.fenetre_params = win

        def fermer_params():
            self.arreter_vumetre()
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", fermer_params)

        frame = tk.Frame(win, padx=20, pady=12)
        frame.pack(fill="both", expand=True)

        # 1. Microphone + bouton Actualiser
        tk.Label(frame, text="1. Microphone :", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        frame_micro = tk.Frame(frame)
        frame_micro.pack(fill="x", pady=(4, 4))

        self.combo_micros = ttk.Combobox(frame_micro, state="readonly")
        self.combo_micros.pack(side="left", fill="x", expand=True)
        self.combo_micros.bind("<<ComboboxSelected>>", self.sur_changement_micro)
        ToolTip(self.combo_micros, "Sélectionnez le microphone qui captera votre voix.")

        btn_refresh = tk.Button(
            frame_micro, text="↻", font=("Segoe UI", 11, "bold"),
            width=3, cursor="hand2", command=self.actualiser_micros_ui
        )
        btn_refresh.pack(side="right", padx=(6, 0))
        ToolTip(btn_refresh, "Actualiser la liste des microphones connectés.")

        # Vu-mètre audio en direct
        frame_vu = tk.Frame(frame)
        frame_vu.pack(fill="x", pady=(2, 10))
        tk.Label(frame_vu, text="Niveau :", font=("Segoe UI", 8), fg="#555").pack(side="left", padx=(0, 6))
        self.canvas_vu = tk.Canvas(frame_vu, height=12, bg="#e9ecef", highlightthickness=1, highlightbackground="#ced4da")
        self.canvas_vu.pack(side="left", fill="x", expand=True)
        self.rect_vu = self.canvas_vu.create_rectangle(0, 0, 0, 12, fill="#28a745", width=0)
        ToolTip(self.canvas_vu, "Indicateur en direct du volume capté par le microphone sélectionné.")

        self.charger_micros(silencieux=True)
        self.remplir_combo_micros()
        self.demarrer_vumetre()

        # 2. Mot déclencheur
        tk.Label(frame, text="2. Mot déclencheur :", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.combo_mots = ttk.Combobox(frame, state="readonly", values=list(MOTS_DISPONIBLES.keys()))
        self.combo_mots.set(self.mot_sauvegarde)
        self.combo_mots.pack(fill="x", pady=(4, 10))
        self.combo_mots.bind("<<ComboboxSelected>>", self.sur_changement_mot)
        ToolTip(self.combo_mots, "Mot unique à prononcer pour déclencher l'action.")

        # 3. Action à déclencher
        tk.Label(frame, text="3. Action à déclencher :", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        actions_preset = [
            "Souris : Clic Droit",
            "Souris : Clic Gauche",
            "Souris : Double-Clic Gauche",
            "Clavier : Touche Entrée",
            "Clavier : Barre Espace",
            "Clavier : Personnalisé (Enregistrer une touche/combinaison)..."
        ]
        self.combo_actions = ttk.Combobox(frame, state="readonly", values=actions_preset)
        self.synchroniser_combo_action()
        self.combo_actions.pack(fill="x", pady=(4, 6))
        self.combo_actions.bind("<<ComboboxSelected>>", self.sur_changement_action)
        ToolTip(self.combo_actions, "Choisissez un clic de souris ou une touche clavier à simuler.")

        frame_bind = tk.Frame(frame, bg="#f0f0f0", bd=1, relief="solid", padx=8, pady=5)
        self.lbl_bind = tk.Label(
            frame_bind, text=f"Action active : {self.formater_action_courte()}",
            font=("Segoe UI", 9, "bold"), bg="#f0f0f0", fg="#333"
        )
        self.lbl_bind.pack(side="left")

        self.btn_bind = tk.Button(
            frame_bind, text="⌨ Définir", font=("Segoe UI", 8, "bold"),
            cursor="hand2", command=self.activer_capture_touche
        )
        self.btn_bind.pack(side="right")
        ToolTip(self.btn_bind, "Cliquez puis appuyez sur la touche ou combinaison souhaitée.")
        frame_bind.pack(fill="x", pady=(0, 8))

        # 3b. Position fixe à l'écran (pour les clics souris)
        frame_pos = tk.Frame(frame, bg="#f8f9fa", bd=1, relief="groove", padx=8, pady=6)
        frame_pos.pack(fill="x", pady=(0, 10))

        self.var_pos_fixe = tk.BooleanVar(value=self.utiliser_position_fixe)
        self.chk_pos_fixe = tk.Checkbutton(
            frame_pos,
            text="Cliquer à une position fixe à l'écran",
            variable=self.var_pos_fixe,
            bg="#f8f9fa",
            font=("Segoe UI", 9),
            command=self.sur_changement_pos_fixe
        )
        self.chk_pos_fixe.pack(side="left")
        ToolTip(self.chk_pos_fixe, "Si coché, clique toujours aux coordonnées enregistrées même si la souris bouge.")

        self.btn_cibler = tk.Button(
            frame_pos,
            text="🎯 Cibler (3s)",
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
            command=self.lancer_ciblage_souris
        )
        self.btn_cibler.pack(side="right")
        ToolTip(self.btn_cibler, "Cliquez puis placez votre curseur sur le bouton cible pendant 3 secondes.")

        self.lbl_coords = tk.Label(
            frame_pos,
            text=f"({self.pos_x}, {self.pos_y})",
            font=("Segoe UI", 8, "bold"),
            bg="#f8f9fa",
            fg="#0056b3"
        )
        self.lbl_coords.pack(side="right", padx=(0, 6))

        # 4. Délai avant déclenchement
        frame_delai = tk.Frame(frame)
        frame_delai.pack(fill="x", pady=(2, 8))
        tk.Label(frame_delai, text="4. Délai avant l'action (secondes) :", font=("Segoe UI", 9, "bold")).pack(side="left")

        self.var_delai = tk.StringVar(value=f"{self.delai_secondes:.1f}")
        self.spin_delai = tk.Spinbox(
            frame_delai, from_=0.0, to=10.0, increment=0.5,
            textvariable=self.var_delai, width=6, font=("Segoe UI", 9),
            command=self.sur_changement_delai
        )
        self.spin_delai.pack(side="right")
        self.spin_delai.bind("<KeyRelease>", self.sur_changement_delai)
        self.spin_delai.bind("<FocusOut>", self.sur_changement_delai)
        ToolTip(self.spin_delai, "Temps d'attente (en secondes) entre le signal vocal et le clic/raccourci.")

        # 5. Son de confirmation (.wav)
        tk.Label(frame, text="5. Son de confirmation (.wav) :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        frame_son = tk.Frame(frame)
        frame_son.pack(fill="x", pady=(4, 10))

        self.lbl_son = tk.Label(
            frame_son, text=self.obtenir_nom_son(), font=("Segoe UI", 8),
            fg="#444", anchor="w", bg="#f4f4f4", padx=6, pady=4, relief="sunken"
        )
        self.lbl_son.pack(side="left", fill="x", expand=True, padx=(0, 5))

        btn_tester_son = tk.Button(frame_son, text="▶", font=("Segoe UI", 8), width=3, cursor="hand2", command=self.jouer_son_confirmation)
        btn_tester_son.pack(side="left", padx=2)
        ToolTip(btn_tester_son, "Écouter le son de confirmation actuel.")

        btn_choisir_son = tk.Button(frame_son, text="📂", font=("Segoe UI", 8), width=3, cursor="hand2", command=self.choisir_fichier_son)
        btn_choisir_son.pack(side="left", padx=2)
        ToolTip(btn_choisir_son, "Choisir un fichier audio personnalisé au format .wav.")

        btn_reset_son = tk.Button(frame_son, text="✖", font=("Segoe UI", 8), width=3, cursor="hand2", command=self.reinitialiser_son)
        btn_reset_son.pack(side="left", padx=(2, 0))
        ToolTip(btn_reset_son, "Revenir au double bip sonore intégré.")

        # 6. Options de comportement & démarrage
        self.var_topmost = tk.BooleanVar(value=self.toujours_premier_plan)
        chk_topmost = tk.Checkbutton(
            frame,
            text="Garder la fenêtre toujours au premier plan",
            variable=self.var_topmost,
            font=("Segoe UI", 9),
            command=self.sur_changement_topmost
        )
        chk_topmost.pack(anchor="w", pady=(2, 2))
        ToolTip(chk_topmost, "Maintient ClicVocal visible au-dessus des autres fenêtres.")

        self.var_autostart = tk.BooleanVar(value=self.est_au_demarrage_windows())
        chk_autostart = tk.Checkbutton(
            frame,
            text="Lancer ClicVocal automatiquement au démarrage de Windows",
            variable=self.var_autostart,
            font=("Segoe UI", 9),
            command=self.sur_changement_autostart
        )
        chk_autostart.pack(anchor="w", pady=(0, 10))
        ToolTip(chk_autostart, "Démarre automatiquement ClicVocal à l'ouverture de votre session Windows.")

        # Pied de page : Mises à jour + Crédits + Fermer
        frame_bas = tk.Frame(frame)
        frame_bas.pack(fill="x", side="bottom")

        btn_maj = tk.Button(
            frame_bas,
            text="🔄 Mises à jour",
            font=("Segoe UI", 9),
            cursor="hand2",
            command=lambda: self.verifier_mise_a_jour(silencieux=False, parent=win)
        )
        btn_maj.pack(side="left")
        ToolTip(btn_maj, "Vérifier sur GitHub si une nouvelle version est disponible.")

        tk.Label(frame_bas, text=f"v{VERSION_ACTUELLE} • par {AUTEUR}", font=("Segoe UI", 8), fg="#888").pack(side="left", padx=(10, 0))

        btn_fermer = tk.Button(
            frame_bas, text="Fermer", font=("Segoe UI", 9, "bold"),
            width=11, cursor="hand2", command=fermer_params
        )
        btn_fermer.pack(side="right")

        win.bind("<KeyPress>", self.capturer_touche)

    # --- VU-MÈTRE AUDIO EN DIRECT ---
    def demarrer_vumetre(self):
        self.arreter_vumetre()
        if not self.micro_sauvegarde or self.micro_sauvegarde not in self.micros:
            return
        device_id = self.micros[self.micro_sauvegarde]
        self.niveau_audio = 0.0

        def _vu_callback(indata, frames, time_info, status):
            samples = np.frombuffer(indata, dtype=np.int16).astype(np.float32)
            if samples.size > 0:
                rms = np.sqrt(np.mean(samples ** 2)) / 32768.0
                self.niveau_audio = min(1.0, rms * 6.0)

        try:
            self.vumetre_stream = sd.RawInputStream(
                samplerate=16000, blocksize=1024, device=device_id,
                dtype="int16", channels=1, callback=_vu_callback
            )
            self.vumetre_stream.start()
            self.animer_vumetre()
        except Exception:
            self.vumetre_stream = None

    def animer_vumetre(self):
        if not (self.fenetre_params and self.fenetre_params.winfo_exists()):
            self.arreter_vumetre()
            return
        try:
            largeur_max = self.canvas_vu.winfo_width()
            if largeur_max <= 1:
                largeur_max = 340
            largeur = int(largeur_max * self.niveau_audio)
            couleur = "#28a745" if self.niveau_audio < 0.75 else "#ffc107"
            if self.niveau_audio > 0.92:
                couleur = "#dc3545"
            self.canvas_vu.coords(self.rect_vu, 0, 0, largeur, 12)
            self.canvas_vu.itemconfig(self.rect_vu, fill=couleur)
        except Exception:
            pass
        self.vumetre_job = self.root.after(50, self.animer_vumetre)

    def arreter_vumetre(self):
        if self.vumetre_job:
            try:
                self.root.after_cancel(self.vumetre_job)
            except Exception:
                pass
            self.vumetre_job = None
        if self.vumetre_stream:
            try:
                self.vumetre_stream.stop()
                self.vumetre_stream.close()
            except Exception:
                pass
            self.vumetre_stream = None

    # --- CIBLAGE COORDONNÉES SOURIS ---
    def sur_changement_pos_fixe(self):
        self.utiliser_position_fixe = self.var_pos_fixe.get()
        self.sauvegarder_config_registre()
        self.lbl_resume.config(text=self.obtenir_texte_resume())

    def lancer_ciblage_souris(self):
        if self.ciblage_actif:
            return
        self.ciblage_actif = True
        self.btn_cibler.config(state="disabled")

        def _compte_a_rebours(sec):
            if not (self.fenetre_params and self.fenetre_params.winfo_exists()):
                self.ciblage_actif = False
                return
            if sec > 0:
                self.btn_cibler.config(text=f"⏳ {sec}s...")
                self.root.after(1000, lambda: _compte_a_rebours(sec - 1))
            else:
                x, y = pyautogui.position()
                self.pos_x, self.pos_y = int(x), int(y)
                self.utiliser_position_fixe = True
                self.var_pos_fixe.set(True)
                self.sauvegarder_config_registre()
                self.lbl_coords.config(text=f"({self.pos_x}, {self.pos_y})")
                self.btn_cibler.config(text="🎯 Cibler (3s)", state="normal")
                self.lbl_resume.config(text=self.obtenir_texte_resume())
                self.ciblage_actif = False
                threading.Thread(target=self.jouer_son_confirmation, daemon=True).start()

        _compte_a_rebours(3)

    # --- GESTION DES MICROPHONES ---
    def charger_micros(self, silencieux=False):
        self.micros = {}
        try:
            devices = sd.query_devices()
            default_in = sd.default.device[0]
        except Exception:
            devices = []
            default_in = -1

        nom_defaut_windows = ""
        for idx, dev in enumerate(devices):
            try:
                if dev['max_input_channels'] > 0 and sd.query_hostapis(dev['hostapi'])['name'] == 'MME':
                    nom = f"{dev['name']}"
                    self.micros[nom] = idx
                    if idx == default_in:
                        nom_defaut_windows = nom
            except Exception:
                continue

        liste_noms = list(self.micros.keys())
        if not liste_noms:
            self.micro_sauvegarde = ""
            if not silencieux:
                messagebox.showwarning("Aucun micro", "Aucun microphone détecté sur cet ordinateur.")
            return

        if self.micro_sauvegarde not in self.micros:
            ancien = self.micro_sauvegarde
            self.micro_sauvegarde = nom_defaut_windows if nom_defaut_windows in self.micros else liste_noms[0]
            self.sauvegarder_config_registre()
            if ancien and not silencieux:
                messagebox.showinfo(
                    "Microphone modifié",
                    f"L'ancien microphone '{ancien}' est introuvable.\nBasculé sur : {self.micro_sauvegarde}"
                )

    def remplir_combo_micros(self):
        if not hasattr(self, "combo_micros"):
            return
        liste_noms = list(self.micros.keys())
        self.combo_micros['values'] = liste_noms
        if self.micro_sauvegarde in self.micros:
            self.combo_micros.set(self.micro_sauvegarde)
        elif liste_noms:
            self.combo_micros.current(0)

    def actualiser_micros_ui(self):
        self.arreter_vumetre()
        try:
            sd._terminate()
            sd._initialize()
        except Exception:
            pass
        self.charger_micros(silencieux=False)
        self.remplir_combo_micros()
        self.demarrer_vumetre()

    def sur_changement_micro(self, event=None):
        nouveau_micro = self.combo_micros.get()
        if nouveau_micro and nouveau_micro in self.micros:
            self.micro_sauvegarde = nouveau_micro
            self.sauvegarder_config_registre()
            self.demarrer_vumetre()

    def sur_changement_mot(self, event=None):
        self.mot_sauvegarde = self.combo_mots.get()
        self.sauvegarder_config_registre()
        self.lbl_resume.config(text=self.obtenir_texte_resume())

    def sur_changement_topmost(self):
        self.toujours_premier_plan = self.var_topmost.get()
        self.appliquer_premier_plan()
        self.sauvegarder_config_registre()

    def sur_changement_autostart(self):
        self.definir_demarrage_windows(self.var_autostart.get())

    # --- PARAMÈTRES AUDIO & DÉLAI ---
    def sur_changement_delai(self, event=None):
        try:
            val = float(self.var_delai.get().replace(",", "."))
            self.delai_secondes = max(0.0, min(30.0, val))
        except ValueError:
            self.delai_secondes = 0.0
        self.sauvegarder_config_registre()
        self.lbl_resume.config(text=self.obtenir_texte_resume())

    def obtenir_nom_son(self):
        if self.fichier_son and os.path.isfile(self.fichier_son):
            return os.path.basename(self.fichier_son)
        return "Double bip intégré (défaut)"

    def choisir_fichier_son(self):
        chemin = filedialog.askopenfilename(
            parent=self.fenetre_params,
            title="Choisir un son de confirmation (.wav)",
            filetypes=[("Fichiers audio WAV", "*.wav")]
        )
        if chemin:
            self.fichier_son = chemin
            self.lbl_son.config(text=self.obtenir_nom_son())
            self.sauvegarder_config_registre()
            threading.Thread(target=self.jouer_son_confirmation, daemon=True).start()

    def reinitialiser_son(self):
        self.fichier_son = ""
        self.lbl_son.config(text=self.obtenir_nom_son())
        self.sauvegarder_config_registre()
        threading.Thread(target=self.jouer_son_confirmation, daemon=True).start()

    def prechauffer_audio(self):
        try:
            silence = np.zeros(int(44100 * 0.05), dtype=np.float32)
            sd.play(silence, 44100, blocking=True)
        except Exception:
            pass

    def jouer_son_confirmation(self):
        if self.fichier_son:
            if os.path.isfile(self.fichier_son):
                try:
                    with wave.open(self.fichier_son, 'rb') as wf:
                        fs = wf.getframerate()
                        n_channels = wf.getnchannels()
                        sampwidth = wf.getsampwidth()
                        frames = wf.readframes(wf.getnframes())

                    if sampwidth == 1:
                        data = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
                    elif sampwidth == 2:
                        data = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
                    elif sampwidth == 4:
                        data = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
                    else:
                        raise ValueError("Format WAV non supporté")

                    if n_channels > 1:
                        data = data.reshape(-1, n_channels)
                        amorce = np.zeros((int(fs * 0.15), n_channels), dtype=np.float32)
                    else:
                        amorce = np.zeros(int(fs * 0.15), dtype=np.float32)

                    signal_complet = np.concatenate([amorce, data])
                    sd.play(signal_complet, fs, blocking=True)
                    return
                except Exception:
                    pass
            else:
                self.fichier_son = ""
                self.sauvegarder_config_registre()
                if self.fenetre_params and self.fenetre_params.winfo_exists():
                    self.root.after(0, lambda: self.lbl_son.config(text=self.obtenir_nom_son()))

        try:
            fs = 44100
            amorce = np.zeros(int(fs * 0.15), dtype=np.float32)
            t1 = np.linspace(0, 0.08, int(fs * 0.08), False)
            bip1 = 0.25 * np.sin(2 * np.pi * 880 * t1)
            silence = np.zeros(int(fs * 0.03))
            t2 = np.linspace(0, 0.12, int(fs * 0.12), False)
            bip2 = 0.25 * np.sin(2 * np.pi * 1320 * t2)
            signal = np.concatenate([amorce, bip1, silence, bip2]).astype(np.float32)
            sd.play(signal, fs, blocking=True)
        except Exception:
            pass

    # --- PARAMÈTRES D'ACTION & BINDING ---
    def synchroniser_combo_action(self):
        if self.type_action == "souris":
            mapping = {"right": 0, "left": 1, "double": 2}
            self.combo_actions.current(mapping.get(self.valeur_action, 0))
        else:
            if self.valeur_action == ["enter"]:
                self.combo_actions.current(3)
            elif self.valeur_action == ["space"]:
                self.combo_actions.current(4)
            else:
                self.combo_actions.current(5)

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

        self.lbl_bind.config(text=f"Action active : {self.formater_action_courte()}", fg="#333")
        self.sauvegarder_config_registre()
        self.lbl_resume.config(text=self.obtenir_texte_resume())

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

        self.lbl_bind.config(text=f"Action active : {self.formater_action_courte()}", fg="#0056b3")
        self.btn_bind.config(state="normal")
        self.sauvegarder_config_registre()
        self.lbl_resume.config(text=self.obtenir_texte_resume())

    def executer_action(self):
        if self.type_action == "souris":
            kwargs = {"x": self.pos_x, "y": self.pos_y} if self.utiliser_position_fixe else {}
            if self.valeur_action == "right":
                pyautogui.rightClick(**kwargs)
            elif self.valeur_action == "left":
                pyautogui.leftClick(**kwargs)
            elif self.valeur_action == "double":
                pyautogui.doubleClick(**kwargs)
        elif self.type_action == "clavier":
            if len(self.valeur_action) == 1:
                pyautogui.press(self.valeur_action[0])
            else:
                pyautogui.hotkey(*self.valeur_action)

    # --- SYSTÈME DE MISE À JOUR GITHUB (SANS QUOTA API) ---
    def creer_contexte_ssl(self):
        ctx = ssl.create_default_context()
        try:
            ctx.load_default_certs()
        except Exception:
            pass
        return ctx

    def ouvrir_url_securisee(self, url, timeout=8):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ClicVocal"})
        try:
            return urllib.request.urlopen(req, timeout=timeout, context=self.creer_contexte_ssl())
        except ssl.SSLCertVerificationError:
            ctx_no_verify = ssl._create_unverified_context()
            return urllib.request.urlopen(req, timeout=timeout, context=ctx_no_verify)

    def verifier_mise_a_jour(self, silencieux=True, parent=None):
        fenetre_cible = parent if parent else self.root

        def _tache():
            try:
                url_latest = f"https://github.com/{GITHUB_REPO}/releases/latest"
                with self.ouvrir_url_securisee(url_latest, timeout=8) as resp:
                    url_finale = resp.geturl()

                if "/releases/tag/" not in url_finale:
                    if not silencieux:
                        self.root.after(0, lambda: messagebox.showinfo(
                            "À jour", "Aucune mise à jour publiée sur GitHub pour le moment.", parent=fenetre_cible
                        ))
                    return

                tag_distant = url_finale.split("/releases/tag/")[-1].strip("/").lstrip("v")
                if not tag_distant:
                    return

                v_dist = tuple(int(x) for x in tag_distant.split("."))
                v_loc = tuple(int(x) for x in VERSION_ACTUELLE.split("."))

                if v_dist > v_loc:
                    url_exe = f"https://github.com/{GITHUB_REPO}/releases/download/v{tag_distant}/Setup_ClicVocal_v{tag_distant}.exe"
                    self.root.after(0, lambda: self.proposer_mise_a_jour(tag_distant, url_exe, fenetre_cible))
                elif not silencieux:
                    self.root.after(0, lambda: messagebox.showinfo(
                        "À jour", f"Vous utilisez déjà la dernière version (v{VERSION_ACTUELLE}).", parent=fenetre_cible
                    ))
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    if not silencieux:
                        self.root.after(0, lambda: messagebox.showinfo(
                            "À jour", "Aucune mise à jour publiée sur GitHub pour le moment.", parent=fenetre_cible
                        ))
                elif not silencieux:
                    code = e.code
                    self.root.after(0, lambda: messagebox.showwarning(
                        "Vérification impossible", f"Erreur serveur GitHub ({code}).", parent=fenetre_cible
                    ))
            except Exception as e:
                if not silencieux:
                    err = str(e)
                    self.root.after(0, lambda: messagebox.showwarning(
                        "Vérification impossible", f"Impossible de contacter GitHub :\n{err}", parent=fenetre_cible
                    ))

        threading.Thread(target=_tache, daemon=True).start()

    def proposer_mise_a_jour(self, nouvelle_version, url_exe, parent):
        reponse = messagebox.askyesno(
            "Mise à jour disponible",
            f"Une nouvelle version de ClicVocal (v{nouvelle_version}) est disponible !\n"
            f"Version actuelle : v{VERSION_ACTUELLE}\n\n"
            "Voulez-vous la télécharger et l'installer automatiquement maintenant ?",
            parent=parent
        )
        if reponse:
            if self.fenetre_params and self.fenetre_params.winfo_exists():
                self.arreter_vumetre()
                self.fenetre_params.destroy()
            self.btn_action.config(text="Téléchargement mise à jour...", state="disabled", bg="#0056b3")
            threading.Thread(target=self.telecharger_et_installer, args=(url_exe,), daemon=True).start()

    def telecharger_et_installer(self, url_exe):
        try:
            chemin_temp = os.path.join(tempfile.gettempdir(), "Setup_ClicVocal_Update.exe")
            with self.ouvrir_url_securisee(url_exe, timeout=30) as resp, open(chemin_temp, "wb") as f:
                f.write(resp.read())
            subprocess.Popen([chemin_temp, "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
            self.root.after(0, self.quitter_application)
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror("Erreur de mise à jour", f"Échec du téléchargement :\n{err}"))
            self.root.after(0, self.modele_pret)

    # --- MOTEUR VOCAL ---
    def charger_modele(self):
        try:
            chemin_model = os.path.join(self.chemin_base, "model")
            self.model = Model(chemin_model)
            self.root.after(0, self.modele_pret)
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror("Erreur Modèle", f"Impossible de charger le dossier 'model' :\n{err}"))

    def modele_pret(self):
        self.btn_action.config(text="▶ DÉMARRER LA CAPTURE", bg="#28a745", state="normal")
        self.lbl_statut.config(text="Prêt.", fg="#28a745")
        self.mettre_a_jour_tray()

    def basculer_ecoute(self):
        if self.model is None:
            return
        if not self.ecoute_active:
            self.charger_micros(silencieux=False)
            if not self.micro_sauvegarde or self.micro_sauvegarde not in self.micros:
                return

            self.ecoute_active = True
            self.btn_action.config(text="⏹ ARRÊTER LA CAPTURE", bg="#dc3545")
            self.lbl_statut.config(text=f"🎤 Écoute active... Dites « {self.mot_sauvegarde.upper()} »", fg="#0056b3")
            self.mettre_a_jour_tray()
            threading.Thread(target=self.boucle_ecoute, daemon=True).start()
        else:
            self.ecoute_active = False
            self.btn_action.config(text="▶ DÉMARRER LA CAPTURE", bg="#28a745")
            self.lbl_statut.config(text="Capture en pause.", fg="#666666")
            self.mettre_a_jour_tray()

    def callback_audio(self, indata, frames, time_info, status):
        if self.ecoute_active:
            self.q.put(bytes(indata))

    def boucle_ecoute(self):
        try:
            device_id = self.micros[self.micro_sauvegarde]
            mot_principal = self.mot_sauvegarde
            variantes = MOTS_DISPONIBLES.get(mot_principal, [mot_principal])
            delai = self.delai_secondes

            vocabulaire = json.dumps(variantes + ["[unk]"], ensure_ascii=False)
            rec = KaldiRecognizer(self.model, 16000, vocabulaire)

            while not self.q.empty():
                self.q.get()

            with sd.RawInputStream(samplerate=16000, blocksize=4000, device=device_id,
                                   dtype="int16", channels=1, callback=self.callback_audio) as stream:
                while self.ecoute_active:
                    if not stream.active:
                        raise RuntimeError("Le microphone a été débranché.")

                    try:
                        data = self.q.get(timeout=0.2)
                    except queue.Empty:
                        continue

                    if rec.AcceptWaveform(data):
                        resultat = json.loads(rec.Result())
                        texte = resultat.get("text", "")
                        if any(v in texte for v in variantes):
                            rec.Reset()
                            threading.Thread(target=self.jouer_son_confirmation, daemon=True).start()

                            if delai > 0:
                                self.root.after(0, lambda d=delai, m=mot_principal.upper(): self.lbl_statut.config(
                                    text=f"⏳ Mot « {m} » détecté ! Déclenchement dans {d:g}s...", fg="#d39e00"
                                ))
                                threading.Timer(delai, self._declencher_avec_confirmation, args=(mot_principal.upper(),)).start()
                            else:
                                self._declencher_avec_confirmation(mot_principal.upper())

        except Exception as e:
            err = str(e)
            self.ecoute_active = False
            self.root.after(0, self.modele_pret)
            self.root.after(0, lambda: messagebox.showerror(
                "Microphone interrompu",
                f"L'écoute s'est arrêtée car le microphone n'est plus disponible :\n{err}"
            ))

    def _declencher_avec_confirmation(self, mot_upper):
        self.executer_action()
        self.root.after(0, lambda: self.lbl_statut.config(
            text=f"✅ Mot « {mot_upper} » détecté → Action exécutée !", fg="#28a745"
        ))


if __name__ == "__main__":
    root = tk.Tk()
    app = ClicVocalApp(root)
    root.mainloop()
