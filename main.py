import os
import re
import sys
import ssl
import time
import wave
import json
import queue
import locale
import shutil
import winreg
import zipfile
import tempfile
import threading
import subprocess
import urllib.error
import urllib.request
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import numpy as np
import sounddevice as sd
from vosk import Model, KaldiRecognizer
import pyautogui
import pystray
from PIL import Image, ImageDraw
from pynput import mouse, keyboard
from locales import MODELES_VOSK, MOTS_PRESETS, TRADUCTIONS, obtenir_urls_modele

VERSION_ACTUELLE = "2.0.4"
GITHUB_REPO = "orocheco/click-vocal"
REG_PATH = r"Software\ClicVocal"
RUN_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"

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

PYNPUT_KEY_MAP = {
    keyboard.Key.enter: "enter",
    keyboard.Key.space: "space",
    keyboard.Key.backspace: "backspace",
    keyboard.Key.tab: "tab",
    keyboard.Key.delete: "delete",
    keyboard.Key.insert: "insert",
    keyboard.Key.home: "home",
    keyboard.Key.end: "end",
    keyboard.Key.page_up: "pageup",
    keyboard.Key.page_down: "pagedown",
    keyboard.Key.up: "up",
    keyboard.Key.down: "down",
    keyboard.Key.left: "left",
    keyboard.Key.right: "right",
}
for i in range(1, 13):
    if hasattr(keyboard.Key, f"f{i}"):
        PYNPUT_KEY_MAP[getattr(keyboard.Key, f"f{i}")] = f"f{i}"


class ToolTip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip_window = None
        self.widget.bind("<Enter>", self.afficher)
        self.widget.bind("<Leave>", self.masquer)

    def afficher(self, event=None):
        if self.tip_window or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_attributes("-topmost", True)
        tw.wm_geometry(f"+{x}+{y}")
        lbl = tk.Label(
            tw, text=self.text, justify="left",
            background="#ffffe0", relief="solid", borderwidth=1,
            font=("Segoe UI", 8), padx=6, pady=3
        )
        lbl.pack()

    def masquer(self, event=None):
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None


class ClicVocalApp:
    def __init__(self, root):
        self.root = root
        self.root.title("ClicVocal")
        self.root.geometry("360x200")
        self.root.resizable(False, False)

        self.ecoute_active = False
        self.model = None
        self.langue_modele_charge = None
        self.q = queue.Queue()
        self.tray_icon = None
        self.fenetre_parametres = None
        self.vumetre_actif = False

        self.config = self.charger_config_registre()
        self.appliquer_icone()
        self.appliquer_topmost()
        self.creer_interface_principale()
        self.initialiser_tray()

        self.root.bind("<Unmap>", self.sur_reduction_fenetre)
        self.root.protocol("WM_DELETE_WINDOW", self.quitter_application)

        threading.Thread(target=self.prechauffer_audio, daemon=True).start()
        threading.Thread(target=self.charger_modele, args=(self.config["langue"],), daemon=True).start()
        self.verifier_mise_a_jour(silencieux=True)

    def t(self, cle, **kwargs):
        lang = self.config.get("langue", "fr")
        dictionnaire = TRADUCTIONS.get(lang, TRADUCTIONS["fr"])
        texte = dictionnaire.get(cle, TRADUCTIONS["fr"].get(cle, cle))
        return texte.format(**kwargs) if kwargs else texte

    def detecter_langue_windows(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as cle:
                inst_lang, _ = winreg.QueryValueEx(cle, "InstallLang")
                if str(inst_lang).lower().startswith("en"):
                    return "en"
                if str(inst_lang).lower().startswith("fr"):
                    return "fr"
        except Exception:
            pass
        try:
            lang_sys = locale.getlocale()[0] or locale.getdefaultlocale()[0] or ""
            if lang_sys.lower().startswith("en"):
                return "en"
        except Exception:
            pass
        return "fr"

    def obtenir_dossier_modeles_appdata(self):
        base = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
        dossier = os.path.join(base, "ClicVocal", "models")
        os.makedirs(dossier, exist_ok=True)
        return dossier

    def trouver_chemin_modele(self, lang):
        chemin_app = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
        if lang == "fr":
            p_default = os.path.join(chemin_app, "model")
            if os.path.isdir(p_default):
                return p_default
        p_bundled = os.path.join(chemin_app, "models", lang)
        if os.path.isdir(p_bundled):
            return p_bundled
        p_appdata = os.path.join(self.obtenir_dossier_modeles_appdata(), lang)
        if os.path.isdir(p_appdata):
            return p_appdata
        return None

    def verifier_ou_telecharger_modele(self, lang, parent_win=None):
        if self.trouver_chemin_modele(lang):
            return True
        info = MODELES_VOSK.get(lang)
        if not info:
            return False

        dl_win = tk.Toplevel(parent_win or self.root)
        dl_win.title(self.t("dl_title"))
        dl_win.geometry("360x130")
        dl_win.resizable(False, False)
        dl_win.transient(parent_win or self.root)
        dl_win.grab_set()
        dl_win.wm_attributes("-topmost", True)
        dl_win.protocol("WM_DELETE_WINDOW", lambda: None)

        nom_lang = "English" if lang == "en" else "Français"
        lbl = tk.Label(dl_win, text=self.t("dl_msg", lang=nom_lang), font=("Segoe UI", 9))
        lbl.pack(pady=(15, 10))
        pb = ttk.Progressbar(dl_win, orient="horizontal", length=300, mode="determinate", maximum=100)
        pb.pack(pady=(0, 15))

        succes = [False]
        erreur_msg = [""]
        def _worker():
            zip_temp = os.path.join(tempfile.gettempdir(), f"vosk_{lang}.zip")
            dossier_dest = os.path.join(self.obtenir_dossier_modeles_appdata(), lang)
            dossier_temp_ext = os.path.join(tempfile.gettempdir(), f"vosk_ext_{lang}")
            try:
                telecharge = False
                for url_cand in obtenir_urls_modele(lang):
                    try:
                        with self.ouvrir_url(url_cand, timeout=60) as resp:
                            total = int(resp.headers.get("Content-Length", 0))
                            recu = 0
                            with open(zip_temp, "wb") as f:
                                while True:
                                    chunk = resp.read(65536)
                                    if not chunk:
                                        break
                                    f.write(chunk)
                                    recu += len(chunk)
                                    if total > 0:
                                        pct = int((recu / total) * 100)
                                        self.root.after(0, lambda v=pct: pb.configure(value=v))
                        if os.path.isfile(zip_temp) and os.path.getsize(zip_temp) > 10 * 1024 * 1024:
                            telecharge = True
                            break
                    except Exception:
                        continue
                if not telecharge:
                    raise RuntimeError("Archive ZIP invalide ou serveurs inaccessibles.")

                self.root.after(0, lambda: (
                    lbl.config(text=self.t("dl_extract")),
                    pb.configure(mode="indeterminate"),
                    pb.start(10)
                ))

                if os.path.exists(dossier_temp_ext):
                    shutil.rmtree(dossier_temp_ext, ignore_errors=True)
                with zipfile.ZipFile(zip_temp, "r") as zf:
                    zf.extractall(dossier_temp_ext)

                sous_dossiers = [os.path.join(dossier_temp_ext, d) for d in os.listdir(dossier_temp_ext) if os.path.isdir(os.path.join(dossier_temp_ext, d))]
                dossier_extrait = sous_dossiers[0]
                if os.path.exists(dossier_dest):
                    shutil.rmtree(dossier_dest, ignore_errors=True)
                shutil.move(dossier_extrait, dossier_dest)
                succes[0] = True
            except Exception as e:
                erreur_msg[0] = str(e)
            finally:
                if os.path.exists(zip_temp):
                    os.remove(zip_temp)
                if os.path.exists(dossier_temp_ext):
                    shutil.rmtree(dossier_temp_ext, ignore_errors=True)
                self.root.after(0, dl_win.destroy)

        threading.Thread(target=_worker, daemon=True).start()
        self.root.wait_window(dl_win)

        if not succes[0]:
            messagebox.showerror(self.t("err_title"), self.t("dl_err", err=erreur_msg[0]), parent=parent_win or self.root)
        return succes[0]

    def charger_config_registre(self):
        lang_defaut = self.detecter_langue_windows()
        config = {
            "langue": lang_defaut, "micro": "", "mot": "photo",
            "type_action": "souris", "valeur_action": "right", "delai": 0.0,
            "wav_path": "", "topmost": True, "pos_fixe": False, "pos_x": 0, "pos_y": 0,
            "macro": [
                {"type": "souris", "valeur": "right", "label": "Clic Droit"},
                {"type": "pause", "valeur": 1.0, "label": "Pause (1.0 s)"},
                {"type": "clavier", "valeur": ["enter"], "label": "Touche [ENTER]"}
            ]
        }
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as cle:
                for k, reg_name, caster in [
                    ("langue", "Langue", str), ("micro", "Micro", str), ("mot", "Mot", str),
                    ("type_action", "TypeAction", str), ("delai", "Delai", float), ("wav_path", "WavPath", str),
                    ("topmost", "Topmost", lambda v: bool(int(v))), ("pos_fixe", "PosFixe", lambda v: bool(int(v))),
                    ("pos_x", "PosX", int), ("pos_y", "PosY", int),
                ]:
                    try:
                        val, _ = winreg.QueryValueEx(cle, reg_name)
                        config[k] = caster(val)
                    except FileNotFoundError:
                        pass
                try:
                    raw_val, _ = winreg.QueryValueEx(cle, "ValeurAction")
                    config["valeur_action"] = json.loads(raw_val) if config["type_action"] == "clavier" else raw_val
                except FileNotFoundError:
                    pass
                try:
                    raw_macro, _ = winreg.QueryValueEx(cle, "Macro")
                    config["macro"] = json.loads(raw_macro)
                except FileNotFoundError:
                    pass
        except FileNotFoundError:
            pass

        if config["langue"] not in TRADUCTIONS:
            config["langue"] = "fr"
        if not config["mot"] or not config["mot"].strip():
            config["mot"] = "photo"
        if config["wav_path"] and not os.path.isfile(config["wav_path"]):
            config["wav_path"] = ""
        return config
    def sauvegarder_config_registre(self):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as cle:
                winreg.SetValueEx(cle, "Langue", 0, winreg.REG_SZ, str(self.config["langue"]))
                winreg.SetValueEx(cle, "Micro", 0, winreg.REG_SZ, str(self.config["micro"]))
                winreg.SetValueEx(cle, "Mot", 0, winreg.REG_SZ, str(self.config["mot"]))
                winreg.SetValueEx(cle, "TypeAction", 0, winreg.REG_SZ, str(self.config["type_action"]))
                val_str = json.dumps(self.config["valeur_action"]) if isinstance(self.config["valeur_action"], list) else str(self.config["valeur_action"])
                winreg.SetValueEx(cle, "ValeurAction", 0, winreg.REG_SZ, val_str)
                winreg.SetValueEx(cle, "Delai", 0, winreg.REG_SZ, str(self.config["delai"]))
                winreg.SetValueEx(cle, "WavPath", 0, winreg.REG_SZ, str(self.config["wav_path"]))
                winreg.SetValueEx(cle, "Topmost", 0, winreg.REG_DWORD, 1 if self.config["topmost"] else 0)
                winreg.SetValueEx(cle, "PosFixe", 0, winreg.REG_DWORD, 1 if self.config["pos_fixe"] else 0)
                winreg.SetValueEx(cle, "PosX", 0, winreg.REG_DWORD, int(self.config["pos_x"]))
                winreg.SetValueEx(cle, "PosY", 0, winreg.REG_DWORD, int(self.config["pos_y"]))
                winreg.SetValueEx(cle, "Macro", 0, winreg.REG_SZ, json.dumps(self.config["macro"]))
        except Exception:
            pass

    def est_au_demarrage_windows(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_PATH) as cle:
                winreg.QueryValueEx(cle, "ClicVocal")
                return True
        except FileNotFoundError:
            return False

    def definir_demarrage_windows(self, activer):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_PATH) as cle:
                if activer:
                    cible = f'"{sys.executable}"' if getattr(sys, "frozen", False) else f'"{sys.executable}" "{os.path.abspath(__file__)}"'
                    winreg.SetValueEx(cle, "ClicVocal", 0, winreg.REG_SZ, cible)
                else:
                    try:
                        winreg.DeleteValue(cle, "ClicVocal")
                    except FileNotFoundError:
                        pass
        except Exception as e:
            messagebox.showerror(self.t("err_title"), self.t("err_startup", err=e))

    def appliquer_icone(self):
        chemin_base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
        chemin_ico = os.path.join(chemin_base, "icone.ico")
        if os.path.isfile(chemin_ico):
            try:
                self.root.iconbitmap(chemin_ico)
            except Exception:
                pass

    def appliquer_topmost(self):
        self.root.wm_attributes("-topmost", bool(self.config.get("topmost", True)))

    def generer_image_tray(self, actif=False):
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        couleur = (40, 167, 69, 255) if actif else (108, 117, 125, 255)
        draw.ellipse((4, 4, 60, 60), fill=couleur, outline=(255, 255, 255, 255), width=4)
        draw.rectangle((26, 18, 38, 36), fill=(255, 255, 255, 255))
        draw.rectangle((30, 36, 34, 46), fill=(255, 255, 255, 255))
        return img

    def construire_menu_tray(self):
        return pystray.Menu(
            pystray.MenuItem(self.t("tray_show"), self.restaurer_fenetre, default=True),
            pystray.MenuItem(self.t("tray_toggle"), lambda: self.root.after(0, self.basculer_ecoute)),
            pystray.MenuItem(self.t("tray_params"), lambda: self.root.after(0, self.ouvrir_parametres)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(self.t("tray_quit"), lambda: self.root.after(0, self.quitter_application))
        )

    def initialiser_tray(self):
        self.tray_icon = pystray.Icon("ClicVocal", self.generer_image_tray(False), self.t("tray_paused"), self.construire_menu_tray())
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def mettre_a_jour_tray(self):
        if self.tray_icon:
            self.tray_icon.icon = self.generer_image_tray(self.ecoute_active)
            self.tray_icon.menu = self.construire_menu_tray()
            self.tray_icon.title = self.t("tray_active", mot=self.config["mot"].upper()) if self.ecoute_active else self.t("tray_paused")

    def sur_reduction_fenetre(self, event):
        if event.widget == self.root and self.root.state() == "iconic":
            self.root.withdraw()

    def restaurer_fenetre(self, icon=None, item=None):
        self.root.after(0, self._restaurer)

    def _restaurer(self):
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.appliquer_topmost()
    def creer_interface_principale(self):
        self.menubar = tk.Menu(self.root)
        self.menubar.add_command(label=self.t("menu_params"), command=self.ouvrir_parametres)
        self.root.config(menu=self.menubar)

        frame = tk.Frame(self.root, padx=20, pady=15)
        frame.pack(fill="both", expand=True)

        self.btn_action = tk.Button(
            frame, text=self.t("btn_loading"), font=("Segoe UI", 12, "bold"),
            bg="#cccccc", fg="white", state="disabled", height=2, width=26,
            cursor="hand2", command=self.basculer_ecoute
        )
        self.btn_action.pack(pady=(5, 10))
        self.tip_btn_action = ToolTip(self.btn_action, self.t("tip_btn_action"))

        self.lbl_resume = tk.Label(frame, text=self.texte_resume(), font=("Segoe UI", 9), fg="#444444")
        self.lbl_resume.pack()

        self.lbl_statut = tk.Label(frame, text=self.t("status_init"), font=("Segoe UI", 9, "bold"), fg="gray")
        self.lbl_statut.pack(pady=(8, 0))

    def rafraichir_interface_langue(self):
        self.menubar = tk.Menu(self.root)
        self.menubar.add_command(label=self.t("menu_params"), command=self.ouvrir_parametres)
        self.root.config(menu=self.menubar)

        self.tip_btn_action.text = self.t("tip_btn_action")
        self.lbl_resume.config(text=self.texte_resume())

        if self.model is None:
            self.btn_action.config(text=self.t("btn_loading"))
            self.lbl_statut.config(text=self.t("status_init"), fg="gray")
        elif self.ecoute_active:
            self.btn_action.config(text=self.t("btn_stop"))
            self.lbl_statut.config(text=self.t("status_listening", mot=self.config["mot"].upper()), fg="#0056b3")
        else:
            self.btn_action.config(text=self.t("btn_start"))
            self.lbl_statut.config(text=self.t("status_ready"), fg="#28a745")

        self.mettre_a_jour_tray()

    def texte_resume(self):
        mot = self.config["mot"].upper()
        t = self.config["type_action"]
        v = self.config["valeur_action"]
        if t == "macro":
            nb = len(self.config.get("macro", []))
            act = self.t("macro_steps", nb=nb, s="s" if nb > 1 else "")
        elif t == "souris":
            noms = {"right": self.t("act_right"), "left": self.t("act_left"), "double": self.t("act_double")}
            act = noms.get(v, self.t("act_right")) if isinstance(v, str) else self.t("act_right")
            if self.config.get("pos_fixe"):
                act += f" ({self.config['pos_x']},{self.config['pos_y']})"
        else:
            act = "+".join(k.upper() for k in v) if isinstance(v, list) else str(v).upper()
        return self.t("summary_fmt", mot=mot, act=act)

    def ouvrir_parametres(self):
        if self.fenetre_parametres and self.fenetre_parametres.winfo_exists():
            self.fenetre_parametres.lift()
            return

        win = tk.Toplevel(self.root)
        self.fenetre_parametres = win
        win.title(self.t("win_params_title"))
        win.geometry("450x625")
        win.resizable(False, False)
        win.transient(self.root)
        win.wm_attributes("-topmost", True)

        frame = tk.Frame(win, padx=18, pady=10)
        frame.pack(fill="both", expand=True)

        f_lang = tk.Frame(frame)
        f_lang.pack(fill="x", pady=(0, 8))
        tk.Label(f_lang, text=self.t("lbl_lang"), font=("Segoe UI", 9, "bold")).pack(side="left")

        lang_options = {"Français": "fr", "English": "en"}
        lang_reverse = {v: k for k, v in lang_options.items()}
        combo_lang = ttk.Combobox(f_lang, state="readonly", values=list(lang_options.keys()), width=18)
        combo_lang.set(lang_reverse.get(self.config["langue"], "Français"))
        combo_lang.pack(side="right")
        tk.Label(frame, text=self.t("lbl_mic"), font=("Segoe UI", 9, "bold")).pack(anchor="w")
        f_mic = tk.Frame(frame)
        f_mic.pack(fill="x", pady=(3, 4))

        self.micros = self.lister_micros()
        combo_mic = ttk.Combobox(f_mic, state="readonly", values=list(self.micros.keys()), width=48)
        combo_mic.pack(side="left", fill="x", expand=True)
        if self.config["micro"] in self.micros:
            combo_mic.set(self.config["micro"])
        elif self.micros:
            combo_mic.current(0)
            self.config["micro"] = combo_mic.get()

        def rafraichir_micros():
            actuel = combo_mic.get()
            self.micros = self.lister_micros()
            combo_mic["values"] = list(self.micros.keys())
            if actuel in self.micros:
                combo_mic.set(actuel)
            elif self.micros:
                combo_mic.current(0)
            self.config["micro"] = combo_mic.get()
            self.sauvegarder_config_registre()

        btn_ref = tk.Button(f_mic, text="↻", font=("Segoe UI", 10, "bold"), width=3, command=rafraichir_micros)
        btn_ref.pack(side="right", padx=(6, 0))
        ToolTip(btn_ref, self.t("tip_refresh_mic"))

        f_vu = tk.Frame(frame)
        f_vu.pack(fill="x", pady=(0, 8))
        tk.Label(f_vu, text=self.t("lbl_level"), font=("Segoe UI", 8), fg="gray").pack(side="left")
        barre_vu = ttk.Progressbar(f_vu, orient="horizontal", length=340, mode="determinate", maximum=100)
        barre_vu.pack(side="right", fill="x", expand=True, padx=(8, 0))

        self.vumetre_actif = True
        def boucle_vumetre():
            while self.vumetre_actif and win.winfo_exists():
                if self.ecoute_active:
                    self.root.after(0, lambda: barre_vu.configure(value=0))
                    time.sleep(0.3)
                    continue
                try:
                    nom = combo_mic.get()
                    dev_id = self.micros.get(nom)
                    if dev_id is not None:
                        with sd.InputStream(samplerate=16000, blocksize=1024, device=dev_id, channels=1, dtype="int16") as s:
                            while self.vumetre_actif and win.winfo_exists() and not self.ecoute_active and combo_mic.get() == nom:
                                data, _ = s.read(1024)
                                niv = min(100, int(np.linalg.norm(data) / 300))
                                self.root.after(0, lambda v=niv: barre_vu.configure(value=v))
                except Exception:
                    time.sleep(0.4)

        threading.Thread(target=boucle_vumetre, daemon=True).start()

        tk.Label(frame, text=self.t("lbl_word"), font=("Segoe UI", 9, "bold")).pack(anchor="w")
        presets_mots = list(MOTS_PRESETS.get(self.config["langue"], MOTS_PRESETS["fr"]).keys())
        combo_mot = ttk.Combobox(frame, state="normal", values=presets_mots, width=54)
        combo_mot.set(self.config["mot"])
        combo_mot.pack(fill="x", pady=(3, 8))

        def sur_changement_langue(e=None):
            nouvelle_lang = lang_options.get(combo_lang.get(), "fr")
            nouveaux_presets = list(MOTS_PRESETS.get(nouvelle_lang, MOTS_PRESETS["fr"]).keys())
            combo_mot["values"] = nouveaux_presets

        combo_lang.bind("<<ComboboxSelected>>", sur_changement_langue)

        tk.Label(frame, text=self.t("lbl_action"), font=("Segoe UI", 9, "bold")).pack(anchor="w")
        f_act = tk.Frame(frame)
        f_act.pack(fill="x", pady=(3, 6))

        presets = [
            self.t("preset_right"), self.t("preset_left"), self.t("preset_double"),
            self.t("preset_enter"), self.t("preset_space"),
            self.t("preset_custom_key"), self.t("preset_macro")
        ]
        combo_act = ttk.Combobox(f_act, state="readonly", values=presets, width=38)
        combo_act.pack(side="left", fill="x", expand=True)
        t_act = self.config["type_action"]
        v_act = self.config["valeur_action"]
        if t_act == "macro":
            combo_act.current(6)
        elif t_act == "souris":
            combo_act.current({"right": 0, "left": 1, "double": 2}.get(v_act, 0))
        elif v_act == ["enter"]:
            combo_act.current(3)
        elif v_act == ["space"]:
            combo_act.current(4)
        else:
            combo_act.current(5)

        self.capturer_touche_flag = False
        lbl_touche = tk.Label(frame, text="", font=("Segoe UI", 8, "bold"), fg="#0056b3")
        lbl_touche.pack(anchor="w", pady=(0, 6))

        def maj_label_action():
            if self.config["type_action"] == "macro":
                nb = len(self.config.get("macro", []))
                lbl_touche.config(text=self.t("lbl_macro_active", nb=nb), fg="#0056b3")
            elif self.config["type_action"] == "clavier" and isinstance(self.config["valeur_action"], list):
                lbl_touche.config(text=self.t("lbl_key_active", keys=" + ".join(k.upper() for k in self.config["valeur_action"])), fg="#0056b3")
            else:
                lbl_touche.config(text="")

        maj_label_action()

        def configurer_action_speciale():
            idx = combo_act.current()
            if idx == 6:
                self.ouvrir_editeur_macro(win, maj_label_action)
            else:
                combo_act.current(5)
                self.capturer_touche_flag = True
                lbl_touche.config(text=self.t("lbl_press_key"), fg="#dc3545")
                win.focus_force()

        btn_bind = tk.Button(f_act, text=self.t("btn_config"), font=("Segoe UI", 8, "bold"), command=configurer_action_speciale)
        btn_bind.pack(side="right", padx=(6, 0))
        ToolTip(btn_bind, self.t("tip_config"))

        def sur_select_action(e=None):
            idx = combo_act.current()
            self.capturer_touche_flag = False
            if idx == 0:
                self.config["type_action"], self.config["valeur_action"] = "souris", "right"
            elif idx == 1:
                self.config["type_action"], self.config["valeur_action"] = "souris", "left"
            elif idx == 2:
                self.config["type_action"], self.config["valeur_action"] = "souris", "double"
            elif idx == 3:
                self.config["type_action"], self.config["valeur_action"] = "clavier", ["enter"]
            elif idx == 4:
                self.config["type_action"], self.config["valeur_action"] = "clavier", ["space"]
            elif idx == 5:
                configurer_action_speciale()
                return
            elif idx == 6:
                self.config["type_action"] = "macro"
                self.ouvrir_editeur_macro(win, maj_label_action)
            maj_label_action()

        combo_act.bind("<<ComboboxSelected>>", sur_select_action)

        def sur_touche(event):
            if not self.capturer_touche_flag:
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
            self.config["type_action"] = "clavier"
            self.config["valeur_action"] = touches
            self.capturer_touche_flag = False
            maj_label_action()

        win.bind("<KeyPress>", sur_touche)
        f_pos = tk.Frame(frame)
        f_pos.pack(fill="x", pady=(2, 8))
        var_pos = tk.BooleanVar(value=self.config["pos_fixe"])
        chk_pos = tk.Checkbutton(f_pos, text=self.t("chk_fixed_pos", x=self.config["pos_x"], y=self.config["pos_y"]), variable=var_pos)
        chk_pos.pack(side="left")

        def cibler_position():
            btn_cible.config(state="disabled")
            def decompte():
                for s in (3, 2, 1):
                    self.root.after(0, lambda sec=s: btn_cible.config(text=self.t("btn_target_wait", s=sec)))
                    time.sleep(1)
                x, y = pyautogui.position()
                self.config["pos_x"], self.config["pos_y"] = x, y
                var_pos.set(True)
                self.root.after(0, lambda: (
                    chk_pos.config(text=self.t("chk_fixed_pos", x=x, y=y)),
                    btn_cible.config(text=self.t("btn_target"), state="normal")
                ))
            threading.Thread(target=decompte, daemon=True).start()

        btn_cible = tk.Button(f_pos, text=self.t("btn_target"), font=("Segoe UI", 8, "bold"), command=cibler_position)
        btn_cible.pack(side="right")
        ToolTip(btn_cible, self.t("tip_target"))

        f_delai = tk.Frame(frame)
        f_delai.pack(fill="x", pady=(0, 8))
        tk.Label(f_delai, text=self.t("lbl_delay"), font=("Segoe UI", 9, "bold")).pack(side="left")
        spin_delai = tk.Spinbox(f_delai, from_=0.0, to=10.0, increment=0.5, width=6, format="%.1f")
        spin_delai.delete(0, "end")
        spin_delai.insert(0, f"{self.config['delai']:.1f}")
        spin_delai.pack(side="right")

        tk.Label(frame, text=self.t("lbl_wav"), font=("Segoe UI", 9, "bold")).pack(anchor="w")
        f_wav = tk.Frame(frame)
        f_wav.pack(fill="x", pady=(3, 8))
        lbl_wav = tk.Label(f_wav, text=os.path.basename(self.config["wav_path"]) if self.config["wav_path"] else self.t("lbl_wav_default"), fg="#444", anchor="w", width=34)
        lbl_wav.pack(side="left")

        def choisir_wav():
            p = filedialog.askopenfilename(parent=win, title=self.t("dlg_wav_title"), filetypes=[(self.t("dlg_wav_filter"), "*.wav")])
            if p:
                self.config["wav_path"] = p
                lbl_wav.config(text=os.path.basename(p))

        def effacer_wav():
            self.config["wav_path"] = ""
            lbl_wav.config(text=self.t("lbl_wav_default"))

        tk.Button(f_wav, text="▶", width=3, command=lambda: threading.Thread(target=self.jouer_son_confirmation, daemon=True).start()).pack(side="right", padx=(2, 0))
        tk.Button(f_wav, text="✖", width=3, command=effacer_wav).pack(side="right", padx=(2, 0))
        tk.Button(f_wav, text="📁", width=3, command=choisir_wav).pack(side="right")

        var_top = tk.BooleanVar(value=self.config["topmost"])
        tk.Checkbutton(frame, text=self.t("chk_topmost"), variable=var_top).pack(anchor="w")

        var_run = tk.BooleanVar(value=self.est_au_demarrage_windows())
        tk.Checkbutton(frame, text=self.t("chk_autostart"), variable=var_run).pack(anchor="w", pady=(2, 8))

        def enregistrer_et_fermer():
            mot_saisi = combo_mot.get().strip().lower()
            if not mot_saisi:
                messagebox.showwarning(self.t("err_title"), self.t("err_empty_word"), parent=win)
                return

            nouvelle_lang = lang_options.get(combo_lang.get(), "fr")
            if nouvelle_lang != self.langue_modele_charge:
                if not self.verifier_ou_telecharger_modele(nouvelle_lang, parent_win=win):
                    return

            self.vumetre_actif = False
            self.config["langue"] = nouvelle_lang
            self.config["micro"] = combo_mic.get()
            self.config["mot"] = mot_saisi
            try:
                self.config["delai"] = max(0.0, float(spin_delai.get()))
            except ValueError:
                self.config["delai"] = 0.0
            self.config["pos_fixe"] = var_pos.get()
            self.config["topmost"] = var_top.get()

            self.definir_demarrage_windows(var_run.get())
            self.sauvegarder_config_registre()
            self.appliquer_topmost()
            win.destroy()

            if nouvelle_lang != self.langue_modele_charge:
                if self.ecoute_active:
                    self.basculer_ecoute()
                self.model = None
                self.btn_action.config(state="disabled", bg="#cccccc")
                self.rafraichir_interface_langue()
                threading.Thread(target=self.charger_modele, args=(nouvelle_lang,), daemon=True).start()
            else:
                self.rafraichir_interface_langue()

        tk.Button(frame, text=self.t("btn_save"), font=("Segoe UI", 10, "bold"), bg="#28a745", fg="white", width=22, command=enregistrer_et_fermer).pack(pady=(2, 6))

        f_bas = tk.Frame(frame)
        f_bas.pack(fill="x", side="bottom")
        tk.Label(f_bas, text=self.t("lbl_footer", ver=VERSION_ACTUELLE), font=("Segoe UI", 8), fg="gray").pack(side="left")
        tk.Button(f_bas, text=self.t("btn_updates"), font=("Segoe UI", 8), command=lambda: self.verifier_mise_a_jour(silencieux=False)).pack(side="right")

        win.protocol("WM_DELETE_WINDOW", enregistrer_et_fermer)
    def ouvrir_editeur_macro(self, parent, callback_maj):
        win = tk.Toplevel(parent)
        win.title(self.t("win_macro_title"))
        win.geometry("460x490")
        win.resizable(False, False)
        win.transient(parent)
        win.grab_set()
        win.wm_attributes("-topmost", True)

        f_rec = tk.LabelFrame(win, text=self.t("grp_macro_rec"), padx=10, pady=8)
        f_rec.pack(fill="x", padx=15, pady=(10, 6))

        var_pauses = tk.BooleanVar(value=True)
        tk.Checkbutton(f_rec, text=self.t("chk_macro_pauses"), variable=var_pauses).pack(anchor="w")

        lbl_rec = tk.Label(f_rec, text=self.t("lbl_macro_hint"), font=("Segoe UI", 8), fg="#444")
        lbl_rec.pack(anchor="w", pady=(2, 6))

        btn_rec = tk.Button(f_rec, text=self.t("btn_macro_rec"), bg="#dc3545", fg="white", font=("Segoe UI", 9, "bold"))
        btn_rec.pack(fill="x")

        tk.Label(win, text=self.t("lbl_macro_steps"), font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=15, pady=(6, 4))

        f_list = tk.Frame(win)
        f_list.pack(fill="both", expand=True, padx=15)

        listbox = tk.Listbox(f_list, font=("Segoe UI", 9), height=9)
        listbox.pack(side="left", fill="both", expand=True)

        def rafraichir():
            listbox.delete(0, tk.END)
            for idx, etape in enumerate(self.config["macro"], 1):
                listbox.insert(tk.END, f"{idx}. {etape['label']}")

        rafraichir()

        def demarrer_enregistrement():
            btn_rec.config(state="disabled", text=self.t("btn_macro_rec_wait"))
            win.grab_release()
            win.withdraw()
            parent.withdraw()
            self.root.withdraw()

            etapes_capturees = []
            dernier_temps = [time.time()]
            modificateurs_actifs = set()
            arret_event = threading.Event()
            lock = threading.Lock()

            def ajouter_pause_si_necessaire(maintenant):
                dt = round(maintenant - dernier_temps[0], 1)
                if var_pauses.get() and etapes_capturees and dt >= 0.2:
                    val_p = min(dt, 10.0)
                    etapes_capturees.append({
                        "type": "pause",
                        "valeur": val_p,
                        "label": self.t("step_pause", s=f"{val_p:.1f}")
                    })
                dernier_temps[0] = maintenant

            def on_click(x, y, button, pressed):
                if not pressed or arret_event.is_set():
                    return
                with lock:
                    maintenant = time.time()
                    ajouter_pause_si_necessaire(maintenant)
                    if button == mouse.Button.left:
                        etapes_capturees.append({"type": "souris", "valeur": "left", "x": int(x), "y": int(y), "label": f"{self.t('step_left')} ({int(x)}, {int(y)})"})
                    elif button == mouse.Button.right:
                        etapes_capturees.append({"type": "souris", "valeur": "right", "x": int(x), "y": int(y), "label": f"{self.t('step_right')} ({int(x)}, {int(y)})"})

            def normaliser_touche(key):
                if key in (keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
                    return "ctrl"
                if key in (keyboard.Key.alt_l, keyboard.Key.alt_r, keyboard.Key.alt_gr):
                    return "alt"
                if key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
                    return "shift"
                if key in PYNPUT_KEY_MAP:
                    return PYNPUT_KEY_MAP[key]
                if hasattr(key, "char") and key.char:
                    c = key.char
                    if ord(c) < 32:
                        return chr(ord(c) + 96)
                    return c.lower()
                return None
            def on_press(key):
                if key == keyboard.Key.esc:
                    arret_event.set()
                    return False
                nom = normaliser_touche(key)
                if not nom:
                    return
                if nom in ("ctrl", "alt", "shift"):
                    modificateurs_actifs.add(nom)
                    return
                with lock:
                    maintenant = time.time()
                    ajouter_pause_si_necessaire(maintenant)
                    combo = sorted(list(modificateurs_actifs)) + [nom]
                    etapes_capturees.append({
                        "type": "clavier",
                        "valeur": combo,
                        "label": self.t("step_key", keys=" + ".join(k.upper() for k in combo))
                    })

            def on_release(key):
                nom = normaliser_touche(key)
                if nom in modificateurs_actifs:
                    modificateurs_actifs.discard(nom)

            def thread_ecoute():
                m_listener = mouse.Listener(on_click=on_click)
                k_listener = keyboard.Listener(on_press=on_press, on_release=on_release)
                m_listener.start()
                k_listener.start()
                arret_event.wait()
                m_listener.stop()
                k_listener.stop()

                def fin_enregistrement():
                    self.root.deiconify()
                    parent.deiconify()
                    win.deiconify()
                    win.grab_set()
                    win.lift()
                    if etapes_capturees:
                        self.config["macro"] = etapes_capturees
                        rafraichir()
                        lbl_rec.config(text=self.t("lbl_macro_done", nb=len(etapes_capturees)), fg="#28a745")
                    else:
                        lbl_rec.config(text=self.t("lbl_macro_none"), fg="#dc3545")
                    btn_rec.config(state="normal", text=self.t("btn_macro_rec"))

                self.root.after(0, fin_enregistrement)

            threading.Thread(target=thread_ecoute, daemon=True).start()

        btn_rec.config(command=demarrer_enregistrement)

        f_ctrl = tk.Frame(f_list)
        f_ctrl.pack(side="right", fill="y", padx=(8, 0))

        def deplacer(delta):
            sel = listbox.curselection()
            if not sel:
                return
            i = sel[0]
            j = i + delta
            if 0 <= j < len(self.config["macro"]):
                self.config["macro"][i], self.config["macro"][j] = self.config["macro"][j], self.config["macro"][i]
                rafraichir()
                listbox.selection_set(j)

        def supprimer():
            sel = listbox.curselection()
            if sel:
                del self.config["macro"][sel[0]]
                rafraichir()

        def vider():
            self.config["macro"] = []
            rafraichir()

        tk.Button(f_ctrl, text="↑", width=3, command=lambda: deplacer(-1)).pack(pady=2)
        tk.Button(f_ctrl, text="↓", width=3, command=lambda: deplacer(1)).pack(pady=2)
        tk.Button(f_ctrl, text="🗑", width=3, fg="#dc3545", command=supprimer).pack(pady=(8, 2))
        tk.Button(f_ctrl, text="🧹", width=3, command=vider).pack(pady=2)
        f_ajout = tk.LabelFrame(win, text=self.t("grp_macro_add"), padx=10, pady=6)
        f_ajout.pack(fill="x", padx=15, pady=8)

        mapping = {
            self.t("step_right"): {"type": "souris", "valeur": "right", "label": self.t("step_right")},
            self.t("step_left"): {"type": "souris", "valeur": "left", "label": self.t("step_left")},
            self.t("step_double"): {"type": "souris", "valeur": "double", "label": self.t("step_double")},
            self.t("step_enter"): {"type": "clavier", "valeur": ["enter"], "label": self.t("step_key", keys="ENTER")},
            self.t("step_space"): {"type": "clavier", "valeur": ["space"], "label": self.t("step_key", keys="SPACE")},
            self.t("step_tab"): {"type": "clavier", "valeur": ["tab"], "label": self.t("step_key", keys="TAB")},
            self.t("step_pause", s="0.5"): {"type": "pause", "valeur": 0.5, "label": self.t("step_pause", s="0.5")},
            self.t("step_pause", s="1.0"): {"type": "pause", "valeur": 1.0, "label": self.t("step_pause", s="1.0")},
            self.t("step_pause", s="2.0"): {"type": "pause", "valeur": 2.0, "label": self.t("step_pause", s="2.0")},
            self.t("step_pause", s="3.0"): {"type": "pause", "valeur": 3.0, "label": self.t("step_pause", s="3.0")},
        }
        choix_etapes = list(mapping.keys())
        combo = ttk.Combobox(f_ajout, values=choix_etapes, state="readonly", width=30)
        combo.current(0)
        combo.pack(side="left", padx=(0, 8))

        def ajouter():
            c = combo.get()
            self.config["macro"].append(dict(mapping[c]))
            rafraichir()

        tk.Button(f_ajout, text=self.t("btn_macro_add"), bg="#28a745", fg="white", font=("Segoe UI", 9, "bold"), command=ajouter).pack(side="left")

        def valider():
            self.config["type_action"] = "macro"
            callback_maj()
            win.destroy()

        tk.Button(win, text=self.t("btn_macro_save"), bg="#0056b3", fg="white", font=("Segoe UI", 10, "bold"), command=valider).pack(pady=(0, 12))

    def lister_micros(self):
        micros = {}
        try:
            devices = sd.query_devices()
            for idx, dev in enumerate(devices):
                if dev['max_input_channels'] > 0 and sd.query_hostapis(dev['hostapi'])['name'] == 'MME':
                    micros[dev['name']] = idx
        except Exception:
            pass
        return micros

    def prechauffer_audio(self):
        try:
            silence = np.zeros(int(44100 * 0.05), dtype=np.float32)
            sd.play(silence, 44100, blocking=True)
        except Exception:
            pass

    def jouer_son_confirmation(self):
        wav_path = self.config.get("wav_path", "")
        if wav_path and os.path.isfile(wav_path):
            try:
                with wave.open(wav_path, 'rb') as wf:
                    sr = wf.getframerate()
                    ch = wf.getnchannels()
                    sw = wf.getsampwidth()
                    raw = wf.readframes(wf.getnframes())
                dtype = {1: np.int8, 2: np.int16, 4: np.int32}.get(sw, np.int16)
                audio = np.frombuffer(raw, dtype=dtype).astype(np.float32) / np.iinfo(dtype).max
                if ch > 1:
                    audio = audio.reshape(-1, ch)
                amorce = np.zeros((int(sr * 0.15), ch) if ch > 1 else int(sr * 0.15), dtype=np.float32)
                sd.play(np.concatenate([amorce, audio]), sr, blocking=True)
                return
            except Exception:
                pass

        try:
            sr = 44100
            amorce = np.zeros(int(sr * 0.15), dtype=np.float32)
            t1 = np.linspace(0, 0.09, int(sr * 0.09), False)
            t2 = np.linspace(0, 0.11, int(sr * 0.11), False)
            bip1 = 0.4 * np.sin(2 * np.pi * 880 * t1)
            pause = np.zeros(int(sr * 0.03), dtype=np.float32)
            bip2 = 0.4 * np.sin(2 * np.pi * 1320 * t2)
            signal = np.concatenate([amorce, bip1, pause, bip2]).astype(np.float32)
            sd.play(signal, sr, blocking=True)
        except Exception:
            pass
    def charger_modele(self, lang="fr"):
        try:
            chemin_model = self.trouver_chemin_modele(lang)
            if not chemin_model:
                self.root.after(0, lambda: self.demander_telechargement_initial(lang))
                return
            self.model = Model(chemin_model)
            self.langue_modele_charge = lang
            self.root.after(0, self.modele_pret)
        except Exception as e:
            err = "Aucune connexion Internet (DNS inaccessible)." if "11001" in str(e) else str(e)
            self.root.after(0, lambda: messagebox.showerror(self.t("err_model_title"), self.t("err_model", err=err)))

    def demander_telechargement_initial(self, lang):
        if self.verifier_ou_telecharger_modele(lang):
            threading.Thread(target=self.charger_modele, args=(lang,), daemon=True).start()
        elif lang != "fr" and self.trouver_chemin_modele("fr"):
            self.config["langue"] = "fr"
            self.sauvegarder_config_registre()
            self.rafraichir_interface_langue()
            threading.Thread(target=self.charger_modele, args=("fr",), daemon=True).start()

    def modele_pret(self):
        self.btn_action.config(text=self.t("btn_start"), bg="#28a745", state="normal")
        self.lbl_statut.config(text=self.t("status_ready"), fg="#28a745")

    def basculer_ecoute(self):
        if not self.ecoute_active:
            self.micros = self.lister_micros()
            if not self.micros:
                messagebox.showerror(self.t("err_no_mic_title"), self.t("err_no_mic"))
                return
            if self.config["micro"] not in self.micros:
                self.config["micro"] = next(iter(self.micros.keys()))
                self.sauvegarder_config_registre()

            self.ecoute_active = True
            self.btn_action.config(text=self.t("btn_stop"), bg="#dc3545")
            self.lbl_statut.config(text=self.t("status_listening", mot=self.config["mot"].upper()), fg="#0056b3")
            self.mettre_a_jour_tray()
            threading.Thread(target=self.boucle_ecoute, daemon=True).start()
        else:
            self.ecoute_active = False
            self.btn_action.config(text=self.t("btn_start"), bg="#28a745")
            self.lbl_statut.config(text=self.t("status_paused"), fg="gray")
            self.mettre_a_jour_tray()

    def callback_audio(self, indata, frames, time_info, status):
        if self.ecoute_active:
            self.q.put(bytes(indata))

    def executer_une_etape(self, etape):
        t = etape["type"]
        v = etape["valeur"]
        if t == "souris":
            if "x" in etape and "y" in etape:
                x, y = etape["x"], etape["y"]
            else:
                x = self.config["pos_x"] if self.config["pos_fixe"] else None
                y = self.config["pos_y"] if self.config["pos_fixe"] else None
            if v == "right":
                pyautogui.rightClick(x=x, y=y)
            elif v == "left":
                pyautogui.leftClick(x=x, y=y)
            elif v == "double":
                pyautogui.doubleClick(x=x, y=y)
        elif t == "clavier":
            if len(v) == 1:
                pyautogui.press(v[0])
            else:
                pyautogui.hotkey(*v)
        elif t == "pause":
            time.sleep(float(v))

    def declencher_sequence(self, mot_affiche):
        threading.Thread(target=self.jouer_son_confirmation, daemon=True).start()
        delai = float(self.config.get("delai", 0.0))
        if delai > 0:
            self.root.after(0, lambda: self.lbl_statut.config(
                text=self.t("status_delay", mot=mot_affiche, delai=delai), fg="#e67e22"
            ))
            time.sleep(delai)
            if not self.ecoute_active:
                return

        if self.config["type_action"] == "macro":
            for etape in self.config.get("macro", []):
                if not self.ecoute_active:
                    break
                self.executer_une_etape(etape)
        else:
            self.executer_une_etape({
                "type": self.config["type_action"],
                "valeur": self.config["valeur_action"]
            })

        self.root.after(0, lambda: self.lbl_statut.config(
            text=self.t("status_triggered", mot=mot_affiche), fg="#28a745"
        ))
    def obtenir_variantes_mot(self, mot_principal):
        lang = self.config.get("langue", "fr")
        presets = MOTS_PRESETS.get(lang, MOTS_PRESETS["fr"])
        mot_nettoye = mot_principal.strip().lower()
        if mot_nettoye in presets:
            return presets[mot_nettoye]
        variantes = [mot_nettoye]
        if "-" in mot_nettoye:
            variantes.append(mot_nettoye.replace("-", " "))
        return list(dict.fromkeys(variantes))

    def boucle_ecoute(self):
        try:
            device_id = self.micros[self.config["micro"]]
            mot_principal = self.config["mot"].strip().lower()
            variantes = self.obtenir_variantes_mot(mot_principal)
            vocabulaire = json.dumps(variantes + ["[unk]"], ensure_ascii=False)
            rec = KaldiRecognizer(self.model, 16000, vocabulaire)

            while not self.q.empty():
                self.q.get()

            with sd.RawInputStream(samplerate=16000, blocksize=4000, device=device_id,
                                   dtype="int16", channels=1, callback=self.callback_audio) as stream:
                while self.ecoute_active:
                    if not stream.active:
                        raise RuntimeError(self.t("err_mic_unplugged"))
                    try:
                        data = self.q.get(timeout=0.2)
                    except queue.Empty:
                        continue

                    if rec.AcceptWaveform(data):
                        resultat = json.loads(rec.Result())
                        texte = resultat.get("text", "")
                        if any(v in texte for v in variantes):
                            rec.Reset()
                            threading.Thread(
                                target=self.declencher_sequence,
                                args=(mot_principal.upper(),),
                                daemon=True
                            ).start()
        except Exception as e:
            err = "Aucune connexion Internet (DNS inaccessible)." if "11001" in str(e) else str(e)
            self.ecoute_active = False
            self.root.after(0, self.mettre_a_jour_tray)
            self.root.after(0, lambda: self.btn_action.config(text=self.t("btn_start"), bg="#28a745"))
            self.root.after(0, lambda: self.lbl_statut.config(text=self.t("status_mic_err"), fg="#dc3545"))
            self.root.after(0, lambda: messagebox.showerror(self.t("err_audio_title"), self.t("err_audio", err=err)))

    def creer_contexte_ssl(self):
        ctx = ssl.create_default_context()
        ctx.load_default_certs()
        return ctx

    def ouvrir_url(self, url, timeout=10):
        import io
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        no_proxy = urllib.request.ProxyHandler({})
        try:
            opener = urllib.request.build_opener(no_proxy, urllib.request.HTTPSHandler(context=self.creer_contexte_ssl()))
            return opener.open(req, timeout=timeout)
        except Exception:
            try:
                opener = urllib.request.build_opener(no_proxy, urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
                return opener.open(req, timeout=timeout)
            except Exception:
                # Secours natif Windows (curl.exe contourne les blocages DNS/SSL de PyInstaller)
                res = subprocess.run(
                    ["curl.exe", "-sS", "-k", "-L", "--max-time", str(timeout), url],
                    capture_output=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
                if res.returncode == 0 and res.stdout:
                    r = io.BytesIO(res.stdout); r.headers = {}; return r
                raise RuntimeError(res.stderr.decode("utf-8", errors="ignore").strip() or "Connexion impossible")

    def verifier_mise_a_jour(self, silencieux=True):
        def _tache():
            try:
                url_releases = "/".join(["https://github.com", GITHUB_REPO, "releases"])
                with self.ouvrir_url(url_releases) as resp:
                    html = resp.read().decode("utf-8", errors="ignore")

                tags = re.findall(r"/releases/tag/v(\d+\.\d+\.\d+)", html)
                if not tags:
                    if not silencieux:
                        self.root.after(0, lambda: messagebox.showinfo(self.t("upd_uptodate_title"), self.t("upd_none")))
                    return

                versions = [tuple(int(x) for x in t.split(".")) for t in set(tags)]
                v_dist = max(versions)
                v_loc = tuple(int(x) for x in VERSION_ACTUELLE.split("."))
                tag_distant = ".".join(str(x) for x in v_dist)

                if v_dist > v_loc:
                    url_assets = "/".join(["https://github.com", GITHUB_REPO, "releases/expanded_assets", f"v{tag_distant}"])
                    with self.ouvrir_url(url_assets) as resp_a:
                        html_a = resp_a.read().decode("utf-8", errors="ignore")
                    m_exe = re.search(rf'href="(/[^"]+/releases/download/v{re.escape(tag_distant)}/[^"]+\.exe)"', html_a)
                    if m_exe:
                        url_exe = "https://github.com" + m_exe.group(1)
                    else:
                        url_exe = "/".join(["https://github.com", GITHUB_REPO, "releases/download", f"v{tag_distant}", f"Setup_ClicVocal_v{tag_distant}.exe"])
                    self.root.after(0, lambda: self.proposer_mise_a_jour(tag_distant, url_exe))
                elif not silencieux:
                    self.root.after(0, lambda: messagebox.showinfo(self.t("upd_uptodate_title"), self.t("upd_latest", ver=VERSION_ACTUELLE)))
            except urllib.error.HTTPError as e:
                if e.code == 404 and not silencieux:
                    self.root.after(0, lambda: messagebox.showinfo(self.t("upd_uptodate_title"), self.t("upd_none")))
                elif not silencieux:
                    code = e.code
                    self.root.after(0, lambda: messagebox.showwarning(self.t("upd_unavail_title"), self.t("upd_srv_err", code=code)))
            except Exception as e:
                if not silencieux:
                    err = str(e)
                    self.root.after(0, lambda: messagebox.showwarning(self.t("upd_unavail_title"), self.t("upd_net_err", err=err)))

        threading.Thread(target=_tache, daemon=True).start()

    def proposer_mise_a_jour(self, nouvelle_version, url_exe):
        rep = messagebox.askyesno(
            self.t("upd_avail_title"),
            self.t("upd_avail_msg", new=nouvelle_version, cur=VERSION_ACTUELLE)
        )
        if rep:
            threading.Thread(target=self.telecharger_et_installer, args=(url_exe,), daemon=True).start()

    def telecharger_et_installer(self, url_exe):
        try:
            chemin_temp = os.path.join(tempfile.gettempdir(), "Setup_ClicVocal_Update.exe")
            with self.ouvrir_url(url_exe, timeout=60) as resp:
                contenu = resp.read()
            if len(contenu) < 1024 * 1024 or not contenu.startswith(b"MZ"):
                raise RuntimeError("Le fichier téléchargé n'est pas un installeur Windows valide (release encore en cours de compilation ?).")
            with open(chemin_temp, "wb") as f:
                f.write(contenu)
            subprocess.Popen([chemin_temp, "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
            self.root.after(0, self.quitter_application)
        except Exception as e:
            err = str(e)
            self.root.after(0, lambda: messagebox.showerror(self.t("upd_dl_err_title"), self.t("upd_dl_err", err=err)))

    def quitter_application(self):
        self.ecoute_active = False
        self.vumetre_actif = False
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = ClicVocalApp(root)
    root.mainloop()
















