import os
import sys
import json
import queue
import threading
import time
import wave
import math
import struct
import ssl
import urllib.request
import urllib.error
import subprocess
import tempfile
import winreg
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import numpy as np
import sounddevice as sd
from vosk import Model, KaldiRecognizer
import pyautogui

try:
    import pystray
    from PIL import Image, ImageDraw
    HAS_TRAY = True
except ImportError:
    HAS_TRAY = False

VERSION_ACTUELLE = "1.6.2"
GITHUB_REPO = "orocheco/clic-vocal"
AUTEUR = "orocheco"
REG_PATH = r"Software\ClicVocal"
REG_RUN_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_RUN_NAME = "ClicVocal"

MOTS_DISPONIBLES = {
    "photo": ["photo"],
    "isen": ["isen", "isène", "is en", "zen"],
    "sourire": ["sourire"],
    "calypso": ["calypso", "camoulox", "calip so"],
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
        self.tip_window = None
        self.id_after = None
        self.widget.bind("<Enter>", self.planifier)
        self.widget.bind("<Leave>", self.cacher)
        self.widget.bind("<ButtonPress>", self.cacher)

    def planifier(self, event=None):
        self.annuler()
        self.id_after = self.widget.after(450, self.afficher)

    def annuler(self):
        if self.id_after:
            self.widget.after_cancel(self.id_after)
            self.id_after = None

    def afficher(self, event=None):
        if self.tip_window or not self.text:
            return
        x = self.widget.winfo_rootx() + 15
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_attributes("-topmost", True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(
            tw, text=self.text, justify="left",
            background="#ffffe0", foreground="#222222",
            relief="solid", borderwidth=1,
            font=("Segoe UI", 8), padx=6, pady=3
        )
        label.pack()

    def cacher(self, event=None):
        self.annuler()
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None


class ClicVocalApp:
    def __init__(self, root):
        self.root = root
        self.root.title("ClicVocal")
        self.root.geometry("330x165")
        self.root.resizable(False, False)

        self.ecoute_active = False
        self.model = None
        self.modele_charge = False
        self.q = queue.Queue()
        self.fenetre_params = None
        self.tray_icon = None
        self.vumetre_actif = False

        # Paramètres par défaut
        self.micro_sauvegarde = ""
        self.mot_choisi = "photo"
        self.type_action = "souris"
        self.valeur_action = "right"
        self.delai_secondes = 0.0
        self.fichier_son = ""
        self.toujours_premier_plan = True
        self.clic_position_fixe = False
        self.clic_x = 0
        self.clic_y = 0

        self.charger_config_registre()
        self.appliquer_icone()
        self.appliquer_premier_plan()
        self.creer_interface_principale()

        if HAS_TRAY:
            self.root.protocol("WM_DELETE_WINDOW", self.reduire_dans_tray)
            threading.Thread(target=self.demarrer_tray, daemon=True).start()
        else:
            self.root.protocol("WM_DELETE_WINDOW", self.quitter_application)

        threading.Thread(target=self.prechauffer_audio, daemon=True).start()
        threading.Thread(target=self.charger_modele, daemon=True).start()
        self.root.after(1500, lambda: self.verifier_mise_a_jour(silencieux=True))

    def appliquer_icone(self):
        try:
            chemin_base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
            chemin_ico = os.path.join(chemin_base, "icone.ico")
            if os.path.isfile(chemin_ico):
                self.root.iconbitmap(chemin_ico)
        except Exception:
            pass

    def appliquer_premier_plan(self):
        try:
            self.root.wm_attributes("-topmost", bool(self.toujours_premier_plan))
        except Exception:
            pass

    # --- GESTION DEMARRAGE WINDOWS ---
    def est_au_demarrage_windows(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_PATH, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, APP_RUN_NAME)
                return bool(val)
        except Exception:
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
            messagebox.showwarning("Démarrage Windows", f"Impossible de modifier le démarrage Windows :\n{e}")

    # --- SYSTEM TRAY ---
    def creer_image_tray(self, actif=False):
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        couleur_fond = (40, 167, 69, 255) if actif else (108, 117, 125, 255)
        draw.ellipse((4, 4, 60, 60), fill=couleur_fond)
        draw.rectangle((26, 16, 38, 36), fill=(255, 255, 255, 255))
        draw.arc((20, 22, 44, 42), start=0, end=180, fill=(255, 255, 255, 255), width=3)
        draw.line((32, 42, 32, 50), fill=(255, 255, 255, 255), width=3)
        draw.line((24, 50, 40, 50), fill=(255, 255, 255, 255), width=3)
        return img

    def demarrer_tray(self):
        if not HAS_TRAY:
            return
        menu = pystray.Menu(
            pystray.MenuItem("Afficher ClicVocal", lambda: self.root.after(0, self.restaurer_fenetre), default=True),
            pystray.MenuItem("Démarrer / Arrêter la capture", lambda: self.root.after(0, self.basculer_ecoute)),
            pystray.MenuItem("Paramètres", lambda: self.root.after(0, self.ouvrir_parametres)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quitter", lambda: self.root.after(0, self.quitter_application))
        )
        self.tray_icon = pystray.Icon("ClicVocal", self.creer_image_tray(False), "ClicVocal - En pause", menu)
        self.tray_icon.run()

    def mettre_a_jour_tray(self):
        if self.tray_icon:
            try:
                self.tray_icon.icon = self.creer_image_tray(self.ecoute_active)
                self.tray_icon.title = f"ClicVocal - {'Écoute active (' + self.mot_choisi.upper() + ')' if self.ecoute_active else 'En pause'}"
            except Exception:
                pass

    def reduire_dans_tray(self):
        self.root.withdraw()
        if self.tray_icon:
            try:
                self.tray_icon.notify("ClicVocal continue en arrière-plan près de l'horloge.", "ClicVocal")
            except Exception:
                pass

    def restaurer_fenetre(self):
        self.root.deiconify()
        self.root.lift()
        self.appliquer_premier_plan()

    def quitter_application(self):
        self.ecoute_active = False
        self.vumetre_actif = False
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.root.destroy()

    # --- REGISTRE ---
    def charger_config_registre(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ) as key:
                self.micro_sauvegarde = self._lire_reg(key, "micro", "")
                mot = self._lire_reg(key, "mot", "photo")
                if mot in MOTS_DISPONIBLES:
                    self.mot_choisi = mot

                t_act = self._lire_reg(key, "type_action", "souris")
                v_act_str = self._lire_reg(key, "valeur_action", '"right"')
                try:
                    v_act = json.loads(v_act_str)
                except Exception:
                    v_act = "right"

                if t_act == "clavier" and isinstance(v_act, list) and len(v_act) > 0:
                    self.type_action = "clavier"
                    self.valeur_action = [str(x) for x in v_act]
                elif t_act == "souris" and isinstance(v_act, str) and v_act in ("right", "left", "double"):
                    self.type_action = "souris"
                    self.valeur_action = v_act
                else:
                    self.type_action = "souris"
                    self.valeur_action = "right"

                try:
                    self.delai_secondes = float(self._lire_reg(key, "delai", "0.0"))
                except ValueError:
                    self.delai_secondes = 0.0

                son = self._lire_reg(key, "fichier_son", "")
                if son and os.path.isfile(son):
                    self.fichier_son = son
                else:
                    self.fichier_son = ""
                    if son:
                        self.sauvegarder_config_registre()

                pp = self._lire_reg(key, "premier_plan", "1")
                self.toujours_premier_plan = (pp == "1")

                self.clic_position_fixe = (self._lire_reg(key, "clic_position_fixe", "0") == "1")
                try:
                    self.clic_x = int(self._lire_reg(key, "clic_x", "0"))
                    self.clic_y = int(self._lire_reg(key, "clic_y", "0"))
                except ValueError:
                    self.clic_x, self.clic_y = 0, 0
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
                winreg.SetValueEx(key, "mot", 0, winreg.REG_SZ, self.mot_choisi)
                winreg.SetValueEx(key, "type_action", 0, winreg.REG_SZ, self.type_action)
                winreg.SetValueEx(key, "valeur_action", 0, winreg.REG_SZ, json.dumps(self.valeur_action))
                winreg.SetValueEx(key, "delai", 0, winreg.REG_SZ, str(self.delai_secondes))
                winreg.SetValueEx(key, "fichier_son", 0, winreg.REG_SZ, self.fichier_son)
                winreg.SetValueEx(key, "premier_plan", 0, winreg.REG_SZ, "1" if self.toujours_premier_plan else "0")
                winreg.SetValueEx(key, "clic_position_fixe", 0, winreg.REG_SZ, "1" if self.clic_position_fixe else "0")
                winreg.SetValueEx(key, "clic_x", 0, winreg.REG_SZ, str(self.clic_x))
                winreg.SetValueEx(key, "clic_y", 0, winreg.REG_SZ, str(self.clic_y))
        except Exception:
            pass

    # --- INTERFACE PRINCIPALE ---
    def creer_interface_principale(self):
        menubar = tk.Menu(self.root)
        menubar.add_command(label="⚙ Paramètres", command=self.ouvrir_parametres)
        menubar.add_command(label="🔄 Mises à jour", command=lambda: self.verifier_mise_a_jour(silencieux=False))
        if HAS_TRAY:
            menubar.add_command(label="🗕 Réduire", command=self.reduire_dans_tray)
        self.root.config(menu=menubar)

        frame = tk.Frame(self.root, padx=20, pady=15)
        frame.pack(fill="both", expand=True)

        self.btn_capture = tk.Button(
            frame,
            text="Chargement du modèle...",
            font=("Segoe UI", 12, "bold"),
            bg="#cccccc",
            fg="white",
            state="disabled",
            height=2,
            width=26,
            cursor="hand2",
            command=self.basculer_ecoute
        )
        self.btn_capture.pack(pady=(5, 10))
        ToolTip(self.btn_capture, "Lance ou arrête la reconnaissance vocale pour déclencher l'action configurée.")

        self.lbl_resume = tk.Label(frame, text=self.obtenir_texte_resume(), font=("Segoe UI", 9), fg="#555555")
        self.lbl_resume.pack()
        ToolTip(self.lbl_resume, "Résumé des réglages actifs (modifiable dans ⚙ Paramètres).")

    def obtenir_texte_resume(self):
        act = self.formater_action_courte()
        if self.type_action == "souris" and self.clic_position_fixe:
            act += f" ({self.clic_x},{self.clic_y})"
        return f"Mot : « {self.mot_choisi.upper()} »  |  Action : {act}"

    def formater_action_courte(self):
        if self.type_action == "souris" and isinstance(self.valeur_action, str):
            mapping = {"right": "Clic Droit", "left": "Clic Gauche", "double": "Double-Clic"}
            return mapping.get(self.valeur_action, "Clic Droit")
        elif self.type_action == "clavier" and isinstance(self.valeur_action, list):
            return "+".join(str(t).upper() for t in self.valeur_action)
        return "Clic Droit"

    # --- MISES A JOUR GITHUB (SSL COMPATIBLE PROXY) ---
    def creer_contexte_ssl(self):
        try:
            ctx = ssl.create_default_context()
            ctx.load_default_certs()
            return ctx
        except Exception:
            ctx = ssl._create_unverified_context()
            return ctx

    def ouvrir_url_securisee(self, req_ou_url, timeout=6):
        try:
            ctx = self.creer_contexte_ssl()
            return urllib.request.urlopen(req_ou_url, timeout=timeout, context=ctx)
        except urllib.error.URLError as e:
            if "CERTIFICATE_VERIFY_FAILED" in str(e):
                ctx_fallback = ssl._create_unverified_context()
                return urllib.request.urlopen(req_ou_url, timeout=timeout, context=ctx_fallback)
            raise

    def verifier_mise_a_jour(self, silencieux=True):
        def _tache():
            try:
                url_api = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
                req = urllib.request.Request(url_api, headers={"User-Agent": "ClicVocal-Updater"})
                with self.ouvrir_url_securisee(req, timeout=6) as resp:
                    data = json.loads(resp.read().decode("utf-8"))

                tag_distant = data.get("tag_name", "").lstrip("v").strip()
                if not tag_distant:
                    return

                v_dist = tuple(int(x) for x in tag_distant.split(".") if x.isdigit())
                v_loc = tuple(int(x) for x in VERSION_ACTUELLE.split(".") if x.isdigit())

                if v_dist > v_loc:
                    url_exe = next(
                        (a["browser_download_url"] for a in data.get("assets", []) if a["name"].endswith(".exe")),
                        None
                    )
                    if url_exe:
                        self.root.after(0, lambda: self.proposer_mise_a_jour(tag_distant, url_exe))
                    elif not silencieux:
                        self.root.after(0, lambda: messagebox.showinfo(
                            "Mise à jour", f"La version v{tag_distant} existe sur GitHub mais l'installeur n'est pas encore prêt."
                        ))
                elif not silencieux:
                    self.root.after(0, lambda: messagebox.showinfo(
                        "À jour", f"ClicVocal v{VERSION_ACTUELLE} (par {AUTEUR}) est déjà à jour."
                    ))
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    if not silencieux:
                        self.root.after(0, lambda: messagebox.showinfo(
                            "À jour", f"ClicVocal v{VERSION_ACTUELLE} (par {AUTEUR}) — aucune nouvelle version publiée."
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
            f"Une nouvelle version de ClicVocal (v{nouvelle_version}) est disponible (version actuelle : v{VERSION_ACTUELLE}).\n\n"
            "Voulez-vous la télécharger et l'installer automatiquement maintenant ?"
        )
        if rep:
            self.btn_capture.config(text="Téléchargement MàJ...", state="disabled", bg="#6c757d")
            threading.Thread(target=self.telecharger_et_installer_maj, args=(url_exe,), daemon=True).start()

    def telecharger_et_installer_maj(self, url_exe):
        try:
            chemin_temp = os.path.join(tempfile.gettempdir(), "Setup_ClicVocal_Update.exe")
            req = urllib.request.Request(url_exe, headers={"User-Agent": "ClicVocal-Updater"})
            with self.ouvrir_url_securisee(req, timeout=30) as resp, open(chemin_temp, "wb") as f_out:
                f_out.write(resp.read())
            subprocess.Popen([chemin_temp, "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
            self.root.after(0, self.quitter_application)
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror("Erreur de mise à jour", f"Échec de l'installation :\n{err}"))
            self.root.after(0, self.modele_pret)

    # --- AUDIO ---
    def prechauffer_audio(self):
        try:
            silence = np.zeros(int(44100 * 0.05), dtype=np.float32)
            sd.play(silence, samplerate=44100, blocking=True)
        except Exception:
            pass

    def jouer_son_confirmation(self):
        threading.Thread(target=self._jouer_son_thread, daemon=True).start()

    def _jouer_son_thread(self):
        if self.fichier_son:
            if os.path.isfile(self.fichier_son):
                try:
                    with wave.open(self.fichier_son, 'rb') as wf:
                        fs = wf.getframerate()
                        n_channels = wf.getnchannels()
                        sampwidth = wf.getsampwidth()
                        frames = wf.readframes(wf.getnframes())

                    if sampwidth == 1:
                        audio = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
                    elif sampwidth == 2:
                        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
                    elif sampwidth == 3:
                        raw = np.frombuffer(frames, dtype=np.uint8).reshape(-1, 3)
                        vals = (raw[:, 0].astype(np.int32) |
                                (raw[:, 1].astype(np.int32) << 8) |
                                (raw[:, 2].astype(np.int32) << 16))
                        vals = np.where(vals >= 0x800000, vals - 0x1000000, vals)
                        audio = vals.astype(np.float32) / 8388608.0
                    elif sampwidth == 4:
                        audio = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
                    else:
                        raise ValueError("Format WAV non supporté")

                    if n_channels > 1:
                        audio = audio.reshape(-1, n_channels)
                        amorce = np.zeros((int(fs * 0.15), n_channels), dtype=np.float32)
                    else:
                        amorce = np.zeros(int(fs * 0.15), dtype=np.float32)

                    audio_complet = np.concatenate([amorce, audio])
                    sd.stop()
                    sd.play(audio_complet, samplerate=fs, blocking=True)
                    return
                except Exception:
                    pass
            else:
                self.fichier_son = ""
                self.sauvegarder_config_registre()

        try:
            fs = 44100
            amorce = np.zeros(int(fs * 0.15), dtype=np.float32)
            t1 = np.linspace(0, 0.08, int(fs * 0.08), False)
            t2 = np.linspace(0, 0.11, int(fs * 0.11), False)
            pause = np.zeros(int(fs * 0.03), dtype=np.float32)
            bip1 = 0.35 * np.sin(2 * np.pi * 880 * t1).astype(np.float32)
            bip2 = 0.35 * np.sin(2 * np.pi * 1320 * t2).astype(np.float32)
            signal = np.concatenate([amorce, bip1, pause, bip2])
            sd.stop()
            sd.play(signal, samplerate=fs, blocking=True)
        except Exception:
            pass

    # --- MODELE VOSK ---
    def charger_modele(self):
        try:
            chemin_base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
            chemin_model = os.path.join(chemin_base, "model")
            self.model = Model(chemin_model)
            self.modele_charge = True
            self.root.after(0, self.modele_pret)
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror("Erreur Modèle", f"Impossible de charger le dossier 'model' :\n{err}"))

    def modele_pret(self):
        if not self.ecoute_active:
            self.btn_capture.config(text="▶ DÉMARRER LA CAPTURE", bg="#28a745", state="normal")

    # --- LISTE MICROS ---
    def lister_micros(self):
        micros = {}
        try:
            devices = sd.query_devices()
            default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device
            nom_defaut = ""
            for idx, dev in enumerate(devices):
                if dev['max_input_channels'] > 0 and sd.query_hostapis(dev['hostapi'])['name'] == 'MME':
                    nom = f"{dev['name']}"
                    micros[nom] = idx
                    if idx == default_in:
                        nom_defaut = nom
            if not nom_defaut and micros:
                nom_defaut = next(iter(micros.keys()))
            return micros, nom_defaut
        except Exception:
            return {}, ""

    # --- CAPTURE VOCALE ---
    def basculer_ecoute(self):
        if not self.modele_charge:
            return

        if not self.ecoute_active:
            micros, nom_defaut = self.lister_micros()
            if not micros:
                messagebox.showerror("Aucun micro", "Aucun microphone détecté sur cet ordinateur.")
                return

            if self.micro_sauvegarde in micros:
                nom_micro_actif = self.micro_sauvegarde
            else:
                nom_micro_actif = nom_defaut
                self.micro_sauvegarde = nom_micro_actif
                self.sauvegarder_config_registre()

            device_id = micros[nom_micro_actif]
            self.ecoute_active = True
            self.vumetre_actif = False
            self.btn_capture.config(text="⏹ ARRÊTER LA CAPTURE", bg="#dc3545")
            self.mettre_a_jour_tray()
            threading.Thread(target=self.boucle_ecoute, args=(device_id,), daemon=True).start()
        else:
            self.ecoute_active = False
            self.btn_capture.config(text="▶ DÉMARRER LA CAPTURE", bg="#28a745")
            self.mettre_a_jour_tray()

    def callback_audio(self, indata, frames, time_info, status):
        if self.ecoute_active:
            self.q.put(bytes(indata))

    def boucle_ecoute(self, device_id):
        try:
            variantes = MOTS_DISPONIBLES.get(self.mot_choisi, ["photo"])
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
                            self.jouer_son_confirmation()
                            rec.Reset()
                            threading.Thread(target=self.declencher_avec_delai, daemon=True).start()
        except Exception as e:
            err = str(e)
            self.ecoute_active = False
            self.root.after(0, self.modele_pret)
            self.root.after(0, self.mettre_a_jour_tray)
            self.root.after(0, lambda: messagebox.showerror("Erreur Micro", f"Capture interrompue :\n{err}"))

    def declencher_avec_delai(self):
        if self.delai_secondes > 0:
            time.sleep(self.delai_secondes)
        if not self.ecoute_active:
            return
        self.executer_action()

    def executer_action(self):
        if self.type_action == "souris":
            coords = (self.clic_x, self.clic_y) if self.clic_position_fixe else (None, None)
            if self.valeur_action == "right":
                pyautogui.rightClick(x=coords[0], y=coords[1])
            elif self.valeur_action == "left":
                pyautogui.leftClick(x=coords[0], y=coords[1])
            elif self.valeur_action == "double":
                pyautogui.doubleClick(x=coords[0], y=coords[1])
        elif self.type_action == "clavier":
            if len(self.valeur_action) == 1:
                pyautogui.press(self.valeur_action[0])
            else:
                pyautogui.hotkey(*self.valeur_action)

    # --- FENETRE PARAMETRES ---
    def ouvrir_parametres(self):
        if self.ecoute_active:
            messagebox.showinfo("Capture en cours", "Arrêtez la capture avant de modifier les paramètres.")
            return

        if self.fenetre_params and self.fenetre_params.winfo_exists():
            self.fenetre_params.lift()
            return

        win = tk.Toplevel(self.root)
        win.title("Paramètres - ClicVocal")
        win.geometry("460x585")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        if self.toujours_premier_plan:
            win.wm_attributes("-topmost", True)
        self.fenetre_params = win
        self.enregistrement_touche = False

        def fermer_params():
            self.vumetre_actif = False
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", fermer_params)

        frame = tk.Frame(win, padx=20, pady=12)
        frame.pack(fill="both", expand=True)

        # 1. Microphone + Actualiser sur la même ligne + Vu-mètre
        tk.Label(frame, text="1. Microphone :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        f_micro = tk.Frame(frame)
        f_micro.pack(fill="x", pady=(3, 4))

        combo_micros = ttk.Combobox(f_micro, state="readonly")
        combo_micros.pack(side="left", fill="x", expand=True)
        ToolTip(combo_micros, "Sélectionnez le microphone qui écoutera votre voix.")

        btn_refresh = tk.Button(f_micro, text="↻", font=("Segoe UI", 11, "bold"), width=3, cursor="hand2")
        btn_refresh.pack(side="left", padx=(6, 0))
        ToolTip(btn_refresh, "Actualiser la liste des microphones connectés.")

        # Vu-mètre audio en direct
        f_vu = tk.Frame(frame)
        f_vu.pack(fill="x", pady=(0, 10))
        tk.Label(f_vu, text="Niveau :", font=("Segoe UI", 8), fg="#555").pack(side="left")
        barre_vu = ttk.Progressbar(f_vu, orient="horizontal", mode="determinate", maximum=100)
        barre_vu.pack(side="left", fill="x", expand=True, padx=(6, 0))
        ToolTip(barre_vu, "Niveau sonore capté en direct par le microphone sélectionné.")

        micros_dict = {}

        def rafraichir_micros():
            nonlocal micros_dict
            micros_dict, nom_defaut = self.lister_micros()
            noms = list(micros_dict.keys())
            combo_micros['values'] = noms
            if not noms:
                combo_micros.set("")
                return
            if self.micro_sauvegarde in micros_dict:
                combo_micros.set(self.micro_sauvegarde)
            else:
                combo_micros.set(nom_defaut)
                self.micro_sauvegarde = nom_defaut
                self.sauvegarder_config_registre()

        def sur_micro_change(event=None):
            choisi = combo_micros.get()
            if choisi:
                self.micro_sauvegarde = choisi
                self.sauvegarder_config_registre()

        combo_micros.bind("<<ComboboxSelected>>", sur_micro_change)
        btn_refresh.config(command=rafraichir_micros)
        rafraichir_micros()

        # Thread du vu-mètre en direct pendant l'ouverture des paramètres
        self.vumetre_actif = True
        niveau_courant = [0.0]

        def boucle_vumetre():
            dernier_id = None
            stream_vu = None
            while self.vumetre_actif and win.winfo_exists():
                try:
                    nom_m = combo_micros.get()
                    dev_id = micros_dict.get(nom_m)
                    if dev_id != dernier_id:
                        if stream_vu:
                            stream_vu.stop()
                            stream_vu.close()
                            stream_vu = None
                        dernier_id = dev_id
                        if dev_id is not None:
                            def cb_vu(indata, frames, t, status):
                                rms = float(np.sqrt(np.mean(indata ** 2)))
                                niveau_courant[0] = min(100.0, rms * 450.0)
                            stream_vu = sd.InputStream(device=dev_id, channels=1, samplerate=16000, blocksize=1024, callback=cb_vu)
                            stream_vu.start()
                    val = niveau_courant[0]
                    win.after(0, lambda v=val: barre_vu.configure(value=v) if barre_vu.winfo_exists() else None)
                except Exception:
                    niveau_courant[0] = 0.0
                time.sleep(0.06)
            if stream_vu:
                try:
                    stream_vu.stop()
                    stream_vu.close()
                except Exception:
                    pass

        threading.Thread(target=boucle_vumetre, daemon=True).start()

        # 2. Mot déclencheur
        tk.Label(frame, text="2. Mot déclencheur :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        combo_mots = ttk.Combobox(frame, state="readonly", values=list(MOTS_DISPONIBLES.keys()))
        combo_mots.set(self.mot_choisi)
        combo_mots.pack(fill="x", pady=(3, 10))
        ToolTip(combo_mots, "Mot unique à prononcer pour déclencher l'action.")

        def sur_mot_change(event=None):
            self.mot_choisi = combo_mots.get()
            self.sauvegarder_config_registre()
            self.lbl_resume.config(text=self.obtenir_texte_resume())

        combo_mots.bind("<<ComboboxSelected>>", sur_mot_change)

        # 3. Action à déclencher + Position cible optionnelle
        tk.Label(frame, text="3. Action à déclencher :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        actions_preset = [
            "Souris : Clic Droit",
            "Souris : Clic Gauche",
            "Souris : Double-Clic Gauche",
            "Clavier : Touche Entrée",
            "Clavier : Barre Espace",
            "Clavier : Personnalisé (Touche / Combinaison)..."
        ]
        combo_actions = ttk.Combobox(frame, state="readonly", values=actions_preset)
        if self.type_action == "souris":
            idx_map = {"right": 0, "left": 1, "double": 2}
            combo_actions.current(idx_map.get(self.valeur_action, 0))
        else:
            if self.valeur_action == ["enter"]:
                combo_actions.current(3)
            elif self.valeur_action == ["space"]:
                combo_actions.current(4)
            else:
                combo_actions.current(5)
        combo_actions.pack(fill="x", pady=(3, 4))
        ToolTip(combo_actions, "Action de souris ou raccourci clavier simulé lors de la détection vocale.")

        f_bind = tk.Frame(frame, bg="#f0f0f0", bd=1, relief="solid", padx=8, pady=4)
        f_bind.pack(fill="x", pady=(0, 6))
        lbl_bind = tk.Label(f_bind, text=f"Action active : {self.formater_action_courte()}", font=("Segoe UI", 8, "bold"), bg="#f0f0f0", fg="#0056b3")
        lbl_bind.pack(side="left")

        btn_bind = tk.Button(f_bind, text="⌨ Définir", font=("Segoe UI", 8, "bold"), cursor="hand2")
        btn_bind.pack(side="right")
        ToolTip(btn_bind, "Cliquez puis appuyez sur n'importe quelle touche ou combinaison (ex: Ctrl+S).")

        # Coordonnées de clic mémorisées
        f_pos = tk.Frame(frame)
        f_pos.pack(fill="x", pady=(0, 10))
        var_pos_fixe = tk.BooleanVar(value=self.clic_position_fixe)
        chk_pos = tk.Checkbutton(f_pos, text="Cliquer à une position fixe :", variable=var_pos_fixe, font=("Segoe UI", 8))
        chk_pos.pack(side="left")
        ToolTip(chk_pos, "Mémorise un point précis de l'écran pour cliquer toujours au même endroit.")

        lbl_coords = tk.Label(f_pos, text=f"({self.clic_x}, {self.clic_y})", font=("Segoe UI", 8, "bold"), fg="#333")
        lbl_coords.pack(side="left", padx=(4, 6))

        btn_cibler = tk.Button(f_pos, text="🎯 Cibler (3s)", font=("Segoe UI", 8), cursor="hand2")
        btn_cibler.pack(side="right")
        ToolTip(btn_cibler, "Cliquez puis placez votre souris sur le bouton cible : position enregistrée après 3 secondes.")

        def maj_etat_pos():
            self.clic_position_fixe = var_pos_fixe.get()
            etat = "normal" if (self.type_action == "souris") else "disabled"
            chk_pos.config(state=etat)
            btn_cibler.config(state="normal" if (etat == "normal" and self.clic_position_fixe) else "disabled")
            self.sauvegarder_config_registre()
            self.lbl_resume.config(text=self.obtenir_texte_resume())

        chk_pos.config(command=maj_etat_pos)

        def lancer_ciblage():
            btn_cibler.config(state="disabled", text="Placez la souris...")
            def _compte_a_rebours(sec):
                if not win.winfo_exists():
                    return
                if sec > 0:
                    btn_cibler.config(text=f"Dans {sec}s...")
                    win.after(1000, lambda: _compte_a_rebours(sec - 1))
                else:
                    pos = pyautogui.position()
                    self.clic_x, self.clic_y = int(pos.x), int(pos.y)
                    self.clic_position_fixe = True
                    var_pos_fixe.set(True)
                    lbl_coords.config(text=f"({self.clic_x}, {self.clic_y})")
                    btn_cibler.config(text="🎯 Cibler (3s)", state="normal")
                    self.sauvegarder_config_registre()
                    self.lbl_resume.config(text=self.obtenir_texte_resume())
                    self.jouer_son_confirmation()
            _compte_a_rebours(3)

        btn_cibler.config(command=lancer_ciblage)
        maj_etat_pos()

        def activer_capture_touche():
            self.enregistrement_touche = True
            combo_actions.current(5)
            lbl_bind.config(text="🔴 Appuyez sur une touche ou combinaison...", fg="#dc3545")
            btn_bind.config(state="disabled")
            win.focus_force()

        def sur_action_change(event=None):
            choix = combo_actions.get()
            self.enregistrement_touche = False
            btn_bind.config(state="normal")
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
                activer_capture_touche()
                return
            lbl_bind.config(text=f"Action active : {self.formater_action_courte()}", fg="#0056b3")
            maj_etat_pos()

        def capturer_touche(event):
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
            touches.append(MAP_TOUCHES.get(event.keysym, event.keysym.lower()))
            self.type_action = "clavier"
            self.valeur_action = touches
            self.enregistrement_touche = False
            lbl_bind.config(text=f"Action active : {self.formater_action_courte()}", fg="#0056b3")
            btn_bind.config(state="normal")
            maj_etat_pos()

        combo_actions.bind("<<ComboboxSelected>>", sur_action_change)
        btn_bind.config(command=activer_capture_touche)
        win.bind("<KeyPress>", capturer_touche)

        # 4. Délai avant action
        f_delai = tk.Frame(frame)
        f_delai.pack(fill="x", pady=(2, 10))
        tk.Label(f_delai, text="4. Délai avant action (sec) :", font=("Segoe UI", 9, "bold")).pack(side="left")

        var_delai = tk.DoubleVar(value=self.delai_secondes)
        spin_delai = tk.Spinbox(f_delai, from_=0.0, to=10.0, increment=0.5, textvariable=var_delai, width=6, format="%.1f")
        spin_delai.pack(side="right")
        ToolTip(spin_delai, "Temps d'attente (en secondes) entre la détection du mot et l'exécution de l'action.")

        def sur_delai_change(*args):
            try:
                self.delai_secondes = round(float(var_delai.get()), 1)
                self.sauvegarder_config_registre()
            except ValueError:
                pass

        var_delai.trace_add("write", sur_delai_change)

        # 5. Son de confirmation (.wav)
        tk.Label(frame, text="5. Son de confirmation (.wav) :", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        f_son = tk.Frame(frame)
        f_son.pack(fill="x", pady=(3, 10))

        nom_son_init = os.path.basename(self.fichier_son) if self.fichier_son else "Double bip intégré"
        lbl_son = tk.Label(f_son, text=nom_son_init, font=("Segoe UI", 8), fg="#333", anchor="w", width=26)
        lbl_son.pack(side="left")

        btn_test_son = tk.Button(f_son, text="▶", font=("Segoe UI", 8), width=3, command=self.jouer_son_confirmation)
        btn_test_son.pack(side="right", padx=(2, 0))
        ToolTip(btn_test_son, "Tester le son de confirmation actuel.")

        def reset_son():
            self.fichier_son = ""
            lbl_son.config(text="Double bip intégré")
            self.sauvegarder_config_registre()

        btn_reset_son = tk.Button(f_son, text="✖", font=("Segoe UI", 8), width=3, command=reset_son)
        btn_reset_son.pack(side="right", padx=(2, 0))
        ToolTip(btn_reset_son, "Revenir au double bip intégré par défaut.")

        def choisir_wav():
            chemin = filedialog.askopenfilename(
                parent=win,
                title="Choisir un fichier audio WAV",
                filetypes=[("Fichiers audio WAV", "*.wav")]
            )
            if chemin and os.path.isfile(chemin):
                self.fichier_son = chemin
                lbl_son.config(text=os.path.basename(chemin))
                self.sauvegarder_config_registre()

        btn_parcourir = tk.Button(f_son, text="Parcourir...", font=("Segoe UI", 8), command=choisir_wav)
        btn_parcourir.pack(side="right")
        ToolTip(btn_parcourir, "Sélectionner un fichier audio .wav personnalisé sur votre ordinateur.")

        # 6. Options fenêtre & démarrage Windows
        var_topmost = tk.BooleanVar(value=self.toujours_premier_plan)

        def sur_topmost_change():
            self.toujours_premier_plan = var_topmost.get()
            self.appliquer_premier_plan()
            win.wm_attributes("-topmost", self.toujours_premier_plan)
            self.sauvegarder_config_registre()

        chk_topmost = tk.Checkbutton(
            frame, text="Garder la fenêtre toujours au premier plan",
            variable=var_topmost, font=("Segoe UI", 9), command=sur_topmost_change
        )
        chk_topmost.pack(anchor="w", pady=(2, 2))
        ToolTip(chk_topmost, "Maintient le bouton de capture visible par-dessus toutes les autres fenêtres.")

        var_autostart = tk.BooleanVar(value=self.est_au_demarrage_windows())
        chk_autostart = tk.Checkbutton(
            frame, text="Lancer ClicVocal au démarrage de Windows",
            variable=var_autostart, font=("Segoe UI", 9),
            command=lambda: self.definir_demarrage_windows(var_autostart.get())
        )
        chk_autostart.pack(anchor="w", pady=(0, 8))
        ToolTip(chk_autostart, "Démarre automatiquement ClicVocal à l'ouverture de votre session Windows.")

        # Bas de fenêtre : Crédits + Fermer
        f_bas = tk.Frame(frame)
        f_bas.pack(fill="x", side="bottom")
        tk.Label(f_bas, text=f"ClicVocal v{VERSION_ACTUELLE} • par {AUTEUR}", font=("Segoe UI", 8), fg="gray").pack(side="left")
        tk.Button(f_bas, text="Fermer", font=("Segoe UI", 9, "bold"), width=12, command=fermer_params).pack(side="right")


if __name__ == "__main__":
    root = tk.Tk()
    app = ClicVocalApp(root)
    root.mainloop()
