"""PMD Gates to Infinity BCSTM audio converter (Tkinter GUI).

Decodes .bcstm (Nintendo 3DS DSP ADPCM / PCM, per vgmstream r2168) to WAV,
optionally converts via bundled FFmpeg (WAV / FLAC / ALAC / MP3 with advanced
audio settings), applies language/*.txt rename rules with track numbering, and
writes configurable metadata and album artwork.
"""
import io
import json
import locale
import math
import os
import re
import sys
import ctypes
from ctypes import wintypes
import queue
import tempfile
import threading
import time
import uuid
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

import bcstm_new as bcstm
import native_gti
import loop_safe as loop_expand
import gti_catalog
import input_scan
import tag_backend
import runtime_tools
import ui_text
import naming
import ffmpeg_tools
import nonloop_edges

# Metadata presets are deliberately kept as exact strings across formats.
ALBUM_JA = "ポケモン不思議のダンジョン　～マグナゲートと∞迷宮～"
ALBUM_EN = "Pokémon Mystery Dungeon: Gates to Infinity"
GAME_ARTIST = "スパイク・チュンソフト"
ARTIST_EN = "Spike Chunsoft"
ALBUM_PRESETS = {
    "album_ja": ALBUM_JA, "album_en": ALBUM_EN,
    "album_fr": "Pokémon Donjon Mystère : les portes de l’Infini",
    "album_de": "Pokémon Mystery Dungeon: Portale in die Unendlichkeit",
    "album_it": "Pokémon Mystery Dungeon: I Portali sull'Infinito",
    "album_es": "Pokémon Mundo misterioso: portales al infinito",
}
ARTIST_PRESETS = {"artist_ja": GAME_ARTIST, "artist_en": ARTIST_EN}
COMPOSERS_JA = "いとうけいすけ,川越康弘"
COMPOSERS_EN = "Keisuke Ito,Yasuhiro Kawagoe"
CUSTOM_METADATA = "Custom（カスタム入力）"
CUSTOM_GENRE = "Custom（カスタム入力）"
ARTIST_CHOICES = (*ARTIST_PRESETS.values(), CUSTOM_METADATA)
ALBUM_CHOICES = (*ALBUM_PRESETS.values(), CUSTOM_METADATA)
COMPOSER_NONE = "None（なし）"
COMPOSER_CHOICES = (COMPOSER_NONE, COMPOSERS_JA, COMPOSERS_EN,
                    CUSTOM_METADATA)
NO_ARTWORK = "なし"
AUTO_ARTWORK = "自動（曲名の言語）"
GUI_LANGUAGES = ("日本語", "English", "한국어", "简体中文", "繁體中文")
GUI_LANGUAGE_CODES = dict(zip(GUI_LANGUAGES, ("ja", "en", "ko", "zh-CN", "zh-TW")))
GUI_LANGUAGE_LABELS = {value: key for key, value in GUI_LANGUAGE_CODES.items()}
UI_OUTPUT_MODES = (("元の音声", "original"),
                   ("イントロ＋ループ", "expand"),
                   ("ループ部分のみ", "loop_only"))


def app_dir():
    """Directory of the app source (dev) or the packaged exe (onedir dist root)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def data_root():
    """Root folder holding resources (rename.txt, artwork, ffmpeg).

    Dev layout: parent of the source directory.
    Packaged layout: resources are bundled next to the exe, so the exe dir
    itself is the data root.
    """
    if getattr(sys, "frozen", False):
        return app_dir()
    return os.path.normpath(os.path.join(app_dir(), os.pardir))


def default_input_folder(game=None):
    return ""


def _bundle_dir():
    """PyInstaller bundle root (onedir ``_internal`` or onefile temp dir)."""
    return getattr(sys, "_MEIPASS", None)


def _load_locale(code):
    """Load locale resources from source, onedir, or onefile package."""
    candidates = [os.path.join(_bundle_dir(), "locales", code + ".json")
                  if _bundle_dir() else "",
                  os.path.join(app_dir(), "_internal", "locales", code + ".json"),
                  os.path.join(app_dir(), "locales", code + ".json")]
    for path in candidates:
        if path and os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as stream:
                    return json.load(stream)
            except (OSError, ValueError):
                break
    return {}


def locale_text(code, value):
    return _load_locale(code).get(value, value)


def settings_path():
    """Per-user writable settings location for installed and source builds."""
    base = os.environ.get("PMD_GTI_SETTINGS_DIR") or os.environ.get("APPDATA") or os.path.join(
        os.path.expanduser("~"), "AppData", "Roaming")
    return os.path.join(base, "PMD_GTI-Music_Paradise_Converter", "settings.json")


def load_user_settings():
    """Read user preferences; corrupt or legacy JSON safely falls back."""
    try:
        path = settings_path()
        if not os.path.isfile(path) and not os.environ.get("PMD_GTI_SETTINGS_DIR"):
            path = os.path.join(os.path.dirname(os.path.dirname(path)), "PMD GTI OST Tool Composer Restore", "settings.json")
        with open(path, encoding="utf-8") as stream:
            value = json.load(stream)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def windows_preferred_language():
    """Return a supported language code using Windows' preferred UI list."""
    tags = []
    if os.name == "nt":
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            get_languages = kernel32.GetUserPreferredUILanguages
            get_languages.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.ULONG),
                                      wintypes.LPWSTR, ctypes.POINTER(wintypes.ULONG)]
            get_languages.restype = wintypes.BOOL
            count = wintypes.ULONG()
            size = wintypes.ULONG()
            flags = 0x8  # MUI_LANGUAGE_NAME: BCP 47 names such as ja-JP.
            if get_languages(flags, ctypes.byref(count), None, ctypes.byref(size)):
                buffer = ctypes.create_unicode_buffer(size.value)
                if get_languages(flags, ctypes.byref(count), buffer,
                                 ctypes.byref(size)):
                    tags = [tag for tag in buffer[:].split("\0") if tag]
        except (AttributeError, OSError, TypeError, ValueError):
            tags = []
    if not tags:
        if os.name == "nt":
            return "ja"
        try:
            fallback = locale.getlocale()[0] or os.environ.get("LANG", "")
        except (TypeError, ValueError):
            fallback = ""
        tags = [fallback.replace("_", "-")]
    return language_code_from_tags(tags)


def language_code_from_tags(tags):
    """Normalize preferred BCP 47 tags, including script-based Chinese."""
    for tag in tags:
        norm = str(tag).replace("_", "-").lower()
        parts = norm.split("-")
        if parts[0] == "ja":
            return "ja"
        if parts[0] == "en":
            return "en"
        if parts[0] == "ko":
            return "ko"
        if parts[0] == "zh":
            if any(p in ("hant", "tw", "hk", "mo") for p in parts[1:]):
                return "zh-TW"
            if any(p in ("hans", "cn", "sg") for p in parts[1:]):
                return "zh-CN"
    return "ja"


def _setting_number(value, default, minimum, maximum, kind=int):
    try:
        result = kind(value)
        if not math.isfinite(float(result)) or not minimum <= result <= maximum:
            return default
        return result
    except (TypeError, ValueError, OverflowError):
        return default


def load_rules(language_key=None, include_unused=False):
    return (gti_catalog.rules_for(language_key or "ja", include_unused),
            str(gti_catalog.data_dir() / "catalog.json"), language_key or "ja")


# Image formats accepted by the artwork dropdown (matched case-insensitively).
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff")


def safe_windows_filename(value):
    """Keep the exact title tag while making its filename Windows-safe."""
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(value))
    value = value.rstrip(" .") or "untitled"
    if value.split(".", 1)[0].upper() in {
            "CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10))}:
        value = "_" + value
    return value


def artwork_dirs():
    """Existing artwork folders, user-editable ones first: the folder beside
    the exe (packaged dist root) / beside the project root (dev), then the
    bundled copy inside the PyInstaller bundle (_internal\\artwork, which
    carries us.PNG / um.PNG shipped with the build)."""
    dirs = []
    seen = set()
    candidates = [os.path.join(data_root(), "artwork"),
                  os.path.join(app_dir(), "artwork"),
                  os.path.join(_bundle_dir(), "artwork") if _bundle_dir()
                  else ""]
    for c in candidates:
        if c and os.path.isdir(c) and os.path.normcase(c) not in seen:
            seen.add(os.path.normcase(c))
            dirs.append(c)
    return dirs


def artwork_dir():
    """Primary artwork folder (None when no artwork folder exists)."""
    dirs = artwork_dirs()
    return dirs[0] if dirs else None


def list_artwork():
    """(filename, absolute path) pairs for every supported image in the
    artwork folders, sorted case-insensitively by name. Files in the
    user-editable folder win over same-named files in the bundled copy."""
    seen = {}
    for d in artwork_dirs():
        for name in sorted(os.listdir(d), key=str.lower):
            if name.lower().endswith(IMAGE_EXTS):
                full = os.path.join(d, name)
                if os.path.isfile(full) and name.lower() not in seen:
                    seen[name.lower()] = (name, full)
    return sorted(seen.values(), key=lambda kv: kv[0].lower())


def default_artwork_label(game, labels, none_label=NO_ARTWORK, language="ja"):
    return none_label


def encode_cover(path):
    """(bytes, mime) ready to embed. PNG/JPEG are used verbatim; every other
    supported format is re-encoded to JPEG via Pillow so MP4 (covr) and ID3
    (APIC) players accept it. Raises on unreadable images."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".png", ".jpg", ".jpeg"):
        with open(path, "rb") as f:
            data = f.read()
        if not data:
            raise ValueError("画像ファイルが空です")
        return data, ("image/png" if ext == ".png" else "image/jpeg")
    from PIL import Image
    with Image.open(path) as img:
        img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        data = buf.getvalue()
    if not data:
        raise ValueError("画像を JPEG に変換できません")
    return data, "image/jpeg"


def load_cover_bytes(game=None, image_path=None):
    return encode_cover(image_path) if image_path and os.path.isfile(image_path) else None


def output_dir_for(folder=None, output_parent=None):
    """Return the selected parent folder's dedicated ``output`` directory."""
    out = os.path.join(output_parent or default_output_parent(), "output")
    if folder:
        root, destination = Path(folder).resolve(), Path(out).resolve()
        if destination == root or root in destination.parents:
            raise ValueError("出力先は入力フォルダの外に指定してください")
    os.makedirs(out, exist_ok=True)
    return out


def default_output_parent():
    return os.path.join(os.path.expanduser("~"), "Music", "PMD_GTI_OST_Unified")


def log_dir():
    d = os.path.join(os.path.dirname(settings_path()), "logs")
    os.makedirs(d, exist_ok=True)
    return d


def new_log_file():
    return os.path.join(log_dir(),
                        "pmd_gti_ost_tool_%s_%s.log"
                        % (time.strftime("%Y%m%d_%H%M%S"), uuid.uuid4().hex[:8]))


def icon_path():
    """Locate the app icon in source, install, or PyInstaller bundle layouts."""
    candidates = [os.path.join(data_root(), "artwork", "gti.ico"),
                  os.path.join(app_dir(), "artwork", "gti.ico"),
                  os.path.join(_bundle_dir(), "artwork", "gti.ico")
                  if _bundle_dir() else ""]
    return next((path for path in candidates if path and os.path.isfile(path)),
                None)


def target_loop_passes(total_frames, loop_start, sample_rate, mode, seam_ms,
                       target_minutes):
    """Return (passes, output_frames) for the nearest target duration.

    The output frame count follows loop_expand.expand(): intro once, each
    additional loop path advances by loop_frames-seam_frames.
    """
    if (mode not in ("expand", "loop_only") or total_frames <= 0 or
            sample_rate <= 0 or loop_start < 0 or loop_start >= total_frames or
            not math.isfinite(target_minutes) or target_minutes <= 0):
        return None
    loop_frames = total_frames - loop_start
    seam_frames = min(loop_frames // 2, max(0, int(round(
        max(0.0, min(float(seam_ms), loop_expand.MAX_SEAM_MS)) *
        sample_rate / 1000.0))))
    step_frames = loop_frames - seam_frames
    if step_frames <= 0:
        return None
    intro_frames = 0 if mode == "loop_only" else loop_start
    target_frames = target_minutes * 60.0 * sample_rate
    passes = int(round((target_frames - intro_frames - seam_frames) /
                       float(step_frames)))
    passes = max(1, min(loop_expand.MAX_REPEATS, passes))
    output_frames = (intro_frames + passes * loop_frames -
                     (passes - 1) * seam_frames)
    return passes, output_frames


def parse_target_minutes(value):
    """Parse the GUI value; blank is manual mode, otherwise require 0..240."""
    raw = str(value).strip()
    if not raw:
        return 0.0
    try:
        minutes = float(raw)
    except (TypeError, ValueError):
        raise ValueError("目標時間は0〜240分の数値で指定してください")
    if not math.isfinite(minutes) or not 0 <= minutes <= 240:
        raise ValueError("目標時間は0〜240分の有限値で指定してください")
    return minutes

class App:
    def _ui_text(self, text):
        return ui_text.translate(text, getattr(self, "gui_language_code", "ja"))

    def _show_message(self, kind, title, message):
        return getattr(messagebox, kind)(self._ui_text(title), self._ui_text(message),
                                         parent=self.root)

    def __init__(self, root):
        self.root = root
        root.title("PMD GTI-Music Paradise Converter V1.2.1")
        width = min(1180, max(970, root.winfo_screenwidth() - 60))
        height = min(1000, max(820, root.winfo_screenheight() - 80))
        root.geometry(f"{width}x{height}")
        root.minsize(970, 820)
        root.resizable(True, True)
        self.msg = queue.Queue()
        self.stop_ev = threading.Event()
        self.worker = None
        self._batch_cfg = {}   # last batch settings snapshot (diagnostics only)
        self._user_settings = load_user_settings()
        preferred_language = windows_preferred_language()
        initial_gui_code = self._user_settings.get("gui_language", preferred_language)
        initial_track_code = self._user_settings.get("track_language", "ja")
        if initial_gui_code not in GUI_LANGUAGE_LABELS:
            initial_gui_code = preferred_language
        if initial_track_code not in naming.LANGUAGE_FILES:
            initial_track_code = "ja"
        self.gui_language_code = initial_gui_code

        style = ttk.Style(root)
        style.configure(".", font=("Segoe UI", 10))
        style.configure("TButton", padding=(8, 3))
        style.configure("Track.TButton", padding=(3, 1))
        pad = {"padx": 6, "pady": 3}
        frm = ttk.Frame(root, padding=12)
        frm.pack(fill="both", expand=True)
        frm.columnconfigure(0, weight=1)
        frm.rowconfigure(4, weight=2)
        frm.rowconfigure(9, weight=0)

        # PSMD-style header: the app icon and exact product name sit together.
        header = ttk.Frame(frm)
        header.grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.header_icon = None
        self._icon_file = icon_path()
        if self._icon_file:
            try:
                root.iconbitmap(self._icon_file)
            except tk.TclError:
                pass
            try:
                from PIL import Image, ImageTk
                with Image.open(self._icon_file) as source:
                    image = source.convert("RGBA")
                image.thumbnail((48, 48), getattr(Image, "Resampling", Image).LANCZOS)
                self.header_icon = ImageTk.PhotoImage(image)
                ttk.Label(header, image=self.header_icon).pack(
                    side="left", padx=(0, 8))
            except Exception:
                self.header_icon = None
        ttk.Label(header, text="PMD GTI-Music Paradise Converter V1.2.1",
                  font=("Segoe UI", 17, "bold")).pack(side="left")

        self.folder_var = tk.StringVar(value=default_input_folder())
        self.game_code_var = tk.StringVar(value="gti")
        self.format_key_var = tk.StringVar(value="FLAC")
        self.format_var = tk.StringVar(value=locale_text("ja", "FLAC"))
        self.language_map = dict(naming.available_languages())
        self.language_code_by_label = {v: k for k, v in self.language_map.items()}
        default_label = naming.language_label(naming.DEFAULT_LANGUAGE)
        self.language_var = tk.StringVar(
            value=naming.language_label(initial_track_code))
        self.gui_language_var = tk.StringVar(
            value=GUI_LANGUAGE_LABELS[initial_gui_code])
        self.genre_var = tk.StringVar(value=locale_text("ja", "Soundtrack"))
        self.genre_choice_var = tk.StringVar(value="soundtrack")
        self.genre_custom_var = tk.StringVar(value="")

        selectors = ttk.Frame(frm)
        selectors.grid(row=1,column=0,sticky="ew",**pad)
        ttk.Label(selectors, text="表示言語").pack(side="left", padx=(0, 5))
        self.gui_language_box = ttk.Combobox(
            selectors, textvariable=self.gui_language_var, state="readonly",
            values=GUI_LANGUAGES, width=12)
        self.gui_language_box.pack(side="left")
        self.gui_language_box.bind("<<ComboboxSelected>>", self._switch_gui_language)
        ttk.Label(selectors, text="曲名の言語").pack(side="left", padx=(18, 5))
        self.language_var = tk.StringVar(
            value=naming.language_label(initial_track_code))
        self.language_box = ttk.Combobox(
            selectors, textvariable=self.language_var, state="readonly",
            values=[label for _key, label in naming.available_languages()], width=13)
        self.language_box.pack(side="left")

        source = ttk.LabelFrame(frm, text="入出力・基本設定", padding=8)
        source.grid(row=2, column=0, sticky="ew", **pad)
        source.columnconfigure(1, weight=1)
        source.columnconfigure(3, weight=1)
        ttk.Label(source, text="入力フォルダ").grid(
            row=0, column=0, sticky="w", padx=6, pady=3)
        ttk.Entry(source, textvariable=self.folder_var).grid(
            row=0, column=1, columnspan=5, sticky="ew", padx=6, pady=3)
        ttk.Button(source, text="参照…", command=self.browse).grid(
            row=0, column=6, padx=6, pady=3)
        self.output_parent_var = tk.StringVar(value=default_output_parent())
        self.output_preview_var = tk.StringVar()
        ttk.Label(source, text="出力フォルダ").grid(
            row=1, column=0, sticky="w", padx=6, pady=3)
        ttk.Entry(source, textvariable=self.output_preview_var,
                  state="readonly").grid(row=1, column=1, columnspan=5,
                                          sticky="ew", padx=6, pady=3)
        self.output_browse_btn = ttk.Button(source, text="変更…",
                                            command=self.browse_output)
        self.output_browse_btn.grid(row=1, column=6, padx=6, pady=3)
        self._refresh_output_preview()
        self.folder_var.trace_add("write", lambda *_a:
                                  self._refresh_output_preview())
        self.output_parent_var.trace_add("write", lambda *_a:
                                         self._refresh_output_preview())

        self.artist_choice_var = tk.StringVar(value=GAME_ARTIST)
        self.artist_custom_var = tk.StringVar()
        self.album_choice_var = tk.StringVar(value=ALBUM_JA)
        self.album_custom_var = tk.StringVar()
        self.composer_choice_var = tk.StringVar(value=COMPOSERS_JA)
        self.composer_custom_var = tk.StringVar()

        self.detail_tabs = ttk.Notebook(frm)
        self.detail_tabs.grid(row=5, column=0, sticky="ew", **pad)
        adv = ttk.Frame(self.detail_tabs, padding=8)
        self.detail_tabs.add(adv, text="音声詳細設定")
        defaults = ffmpeg_tools.DEFAULT_SETTINGS
        self._adv_boxes = {}
        self.rate_map = dict(ffmpeg_tools.SAMPLE_RATE_CHOICES)
        self.channels_map = dict(ffmpeg_tools.CHANNEL_CHOICES)
        self.bitdepth_map = dict(ffmpeg_tools.BIT_DEPTH_CHOICES["WAV"])
        self.flac_map = dict(ffmpeg_tools.FLAC_COMPRESSION_CHOICES)
        self.bitrate_map = dict(ffmpeg_tools.MP3_BITRATE_CHOICES)
        self.mp3_mode_map = dict(ffmpeg_tools.MP3_MODE_CHOICES)
        self.rate_var = tk.StringVar(value=self._default_label(
            ffmpeg_tools.SAMPLE_RATE_CHOICES, defaults["sample_rate"]))
        self.channels_var = tk.StringVar(value=self._default_label(
            ffmpeg_tools.CHANNEL_CHOICES, defaults["channels"]))
        self.bitdepth_var = tk.StringVar(value=self._default_label(
            ffmpeg_tools.BIT_DEPTH_CHOICES["WAV"], defaults["bit_depth"]))
        self.flac_level_var = tk.StringVar(value=self._default_label(
            ffmpeg_tools.FLAC_COMPRESSION_CHOICES, defaults["flac_level"]))
        self.mp3_bitrate_var = tk.StringVar(value=self._default_label(
            ffmpeg_tools.MP3_BITRATE_CHOICES, defaults["mp3_bitrate"]))
        self.mp3_mode_var = tk.StringVar(value=self._default_label(
            ffmpeg_tools.MP3_MODE_CHOICES, defaults["mp3_mode"]))
        specs = [("出力形式", self.format_var,
                  tuple((name, name) for name in ffmpeg_tools.FORMATS), "format"),
                 ("サンプルレート", self.rate_var,
                  ffmpeg_tools.SAMPLE_RATE_CHOICES, "rate"),
                 ("チャンネル", self.channels_var,
                  ffmpeg_tools.CHANNEL_CHOICES, "channels"),
                 ("ビット深度", self.bitdepth_var,
                  ffmpeg_tools.BIT_DEPTH_CHOICES["WAV"], "bitdepth"),
                 ("FLAC圧縮レベル", self.flac_level_var,
                  ffmpeg_tools.FLAC_COMPRESSION_CHOICES, "flac"),
                 ("MP3ビットレート", self.mp3_bitrate_var,
                  ffmpeg_tools.MP3_BITRATE_CHOICES, "mp3_bitrate"),
                 ("MP3モード", self.mp3_mode_var,
                  ffmpeg_tools.MP3_MODE_CHOICES, "mp3_mode")]
        for i, (label, var, choices, key) in enumerate(specs):
            row, col = divmod(i, 4)
            display_choices = self._choice_labels(choices)
            source_labels = [choice[0] for choice in choices]
            if var.get() in source_labels and display_choices:
                var.set(display_choices[source_labels.index(var.get())])
            ttk.Label(adv, text=label).grid(row=row * 2, column=col,
                                            sticky="w")
            box = ttk.Combobox(adv, textvariable=var, state="readonly",
                               width=18, values=display_choices)
            box.grid(row=row * 2 + 1, column=col, sticky="ew")
            self._adv_boxes[key] = box
        self.format_box = self._adv_boxes["format"]
        self.format_box.bind("<<ComboboxSelected>>", self._format_changed)
        for col in range(4):
            adv.columnconfigure(col, weight=1)
        self.format_key_var.trace_add("write",
                                  lambda *_a: self._update_advanced_state())
        self._update_advanced_state()
        self.rename_var = tk.BooleanVar(value=True)   # always applied (no GUI control)
        self.unmapped_var = tk.BooleanVar(value=False)
        self.unused_var = tk.BooleanVar(value=False)
        self.effects_var = tk.BooleanVar(value=False)
        self.track_loops = {}
        options = ttk.LabelFrame(frm, text="出力オプション・メタデータ", padding=8)
        options.grid(row=3, column=0, sticky="ew", **pad)
        metadata = ttk.LabelFrame(options, text="メタデータ", padding=6)
        metadata.grid(row=0, column=0, columnspan=5, sticky="ew", padx=6,
                      pady=(5, 2))
        for col, weight in enumerate((3, 4, 2)):
            metadata.columnconfigure(col, weight=weight)
        self.artist_box, self.artist_entry = self._metadata_controls(
            metadata, 0, "アーティスト", self.artist_choice_var,
            self.artist_custom_var, ARTIST_CHOICES)
        self.album_box, self.album_entry = self._metadata_controls(
            metadata, 1, "アルバム", self.album_choice_var,
            self.album_custom_var, ALBUM_CHOICES)
        self.composer_box, self.composer_entry = self._metadata_controls(
            metadata, 0, "作曲者", self.composer_choice_var,
            self.composer_custom_var, COMPOSER_CHOICES, row=3, span=3)
        ttk.Label(metadata, text="ジャンル").grid(row=0, column=2,
                                                   sticky="w", padx=6, pady=(1, 2))
        self.genre_box = ttk.Combobox(metadata, textvariable=self.genre_var,
            state="readonly", width=24,
            values=[locale_text("ja", k) for k in
                    ("Soundtrack", "Video Game", CUSTOM_GENRE)])
        self.genre_box.grid(row=1, column=2, sticky="ew", padx=6, pady=2)
        self.genre_entry = ttk.Entry(metadata, textvariable=self.genre_custom_var)
        self.genre_entry.grid(row=2, column=2, sticky="ew", padx=6, pady=2)
        self.genre_entry.configure(state="disabled")
        for box in (self.artist_box, self.album_box, self.composer_box,
                    self.genre_box):
            box.bind("<<ComboboxSelected>>", self._metadata_choice_changed)
        self._update_metadata_state()

        # ジャケット画像 (Artwork): dropdown of the images actually present in
        # the artwork folder + プレビュー / 更新. The selection is captured once
        # per batch in start() and reused for every track of that batch.
        self.artwork_mode_var = tk.StringVar(value="auto")
        self.artwork_var = tk.StringVar(
            value=locale_text(self.gui_language_code, AUTO_ARTWORK))
        self.artwork_map = {}
        self.external_artwork_path = self._user_settings.get("custom_artwork_path")
        ttk.Label(options, text="カバーアート").grid(
            row=1, column=0, sticky="w", padx=6, pady=3)
        self.artwork_box = ttk.Combobox(options, textvariable=self.artwork_var,
                                        state="readonly", width=32)
        self.artwork_box.grid(row=1, column=1, sticky="ew", padx=6)
        self.artwork_box.bind("<<ComboboxSelected>>", self._artwork_choice_changed)
        ttk.Button(options, text="プレビュー",
                   command=self.preview_artwork).grid(row=1, column=2, padx=6)
        ttk.Button(options, text="更新",
                   command=self.refresh_artwork).grid(row=1, column=3, padx=6)
        ttk.Button(options, text="画像を選択…",
                   command=self.browse_artwork).grid(row=1, column=4, padx=6)
        options.columnconfigure(1, weight=1)

        # 出力構成 (track output): a BCSTM stores ONE loop pass
        # [loop_start, num_samples) and the game re-enters that pass forever, so
        # the export can be the file as-is, intro + loop x N, or the loop region
        # only. Special tracks (loop_expand.EXCLUDED_TRACKS) are never expanded.
        loopf = ttk.Frame(self.detail_tabs, padding=8)
        self.detail_tabs.add(loopf, text="ループ設定")
        self.mode_var = tk.StringVar(
            value=next(label for label, key in UI_OUTPUT_MODES
                       if key == loop_expand.DEFAULT_MODE))
        ttk.Label(loopf, text="ループモード").grid(row=0, column=0,
                                                        sticky="w", padx=6)
        self.mode_box = ttk.Combobox(
            loopf, textvariable=self.mode_var, state="readonly", width=26,
            values=[label for label, _key in UI_OUTPUT_MODES])
        self.mode_box.grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(loopf, text="設定方法").grid(row=0, column=2,
                                                  sticky="w", padx=6)
        self.loop_control_var = tk.StringVar(value="manual")
        self.loop_control_display_var = tk.StringVar(
            value=locale_text("ja", "__loop_manual"))
        self.loop_control_box = ttk.Combobox(
            loopf, textvariable=self.loop_control_display_var,
            state="readonly", width=20,
            values=[locale_text("ja", "__loop_manual"),
                    locale_text("ja", "__loop_auto")])
        self.loop_control_box.grid(row=0, column=3, sticky="w", padx=6)
        self.loop_control_display_var.set(locale_text("ja", "__loop_manual"))
        self.loop_control_box.bind("<<ComboboxSelected>>",
                                   self._loop_control_changed)
        self.repeats_label = ttk.Label(loopf, text="ループ回数（合計パス数）")
        self.repeats_label.grid(row=1, column=0, sticky="w", padx=6)
        self.target_label = ttk.Label(loopf, text="目標再生時間（分）")
        self.target_label.grid(row=1, column=0, sticky="w", padx=6)
        self.loop_minutes_var = tk.StringVar(value="")
        self.loop_minutes_box = ttk.Entry(loopf, textvariable=self.loop_minutes_var,
                                          width=8)
        self.loop_minutes_box.grid(row=1, column=1, sticky="w", padx=6)
        self.repeats_var = tk.IntVar(value=loop_expand.DEFAULT_REPEATS)
        self.repeats_box = ttk.Spinbox(loopf, from_=1,
                                       to=loop_expand.MAX_REPEATS, width=5,
                                       textvariable=self.repeats_var)
        self.repeats_box.grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(loopf, text="フェードアウト（秒）").grid(row=1, column=2,
                                                              sticky="w", padx=6)
        self.fade_var = tk.DoubleVar(value=loop_expand.DEFAULT_FADE_SECONDS)
        self.fade_box = ttk.Spinbox(loopf, from_=0.0,
                                    to=loop_expand.MAX_FADE_SECONDS,
                                    increment=0.5, width=6,
                                    textvariable=self.fade_var)
        self.fade_box.grid(row=1, column=3, sticky="w", padx=6)
        # 継ぎ目 (seam): 0 ms = ゲームと同じハードカット (目立たない);
        # > 0 = equal-power crossfade (出力が seam 分短くなる).
        ttk.Label(loopf, text="クロスフェード（ミリ秒）").grid(row=2, column=0,
                                                       sticky="w", padx=6)
        self.seam_var = tk.DoubleVar(value=loop_expand.DEFAULT_SEAM_MS)
        self.seam_box = ttk.Spinbox(loopf, from_=0.0,
                                    to=loop_expand.MAX_SEAM_MS, increment=5.0,
                                    width=6, textvariable=self.seam_var)
        self.seam_box.grid(row=2, column=1, sticky="w", padx=6)
        ttk.Label(loopf, text="並列処理数").grid(row=2, column=2,
                                                       sticky="w", padx=6)
        self.workers_var = tk.StringVar(value="4")
        self.workers_box = ttk.Spinbox(loopf, from_=1, to=8, width=6,
                                       textvariable=self.workers_var)
        self.workers_box.grid(row=2, column=3, sticky="w", padx=6)
        self.loop_note_var = tk.StringVar()
        ttk.Label(loopf, textvariable=self.loop_note_var, wraplength=1080,
                  justify="left").grid(row=3, column=0, columnspan=4,
                                       sticky="ew", padx=6, pady=(5, 0))
        for col in range(4):
            loopf.columnconfigure(col, weight=1 if col in (1, 3) else 0)
        self.mode_var.trace_add("write",
                                lambda *_a: self._update_loop_state())
        self.loop_minutes_var.trace_add("write",
                                        lambda *_a: self._update_loop_state())
        self.loop_control_var.trace_add("write",
                                        lambda *_a: self._update_loop_state())
        self.target_label.grid_remove()
        self.loop_minutes_box.grid_remove()
        self._update_loop_state()

        # 曲の選択 (Track selection): one checkbox per BCSTM found in the
        # input folder (labelled with the current language file's track
        # number + title when a rule matches). Unchecked tracks are excluded
        # from the batch entirely.
        trackf = ttk.LabelFrame(frm, text="曲の選択")
        trackf.grid(row=4, column=0, sticky="nsew", **pad)
        self.track_canvas = tk.Canvas(trackf, height=200, highlightthickness=0)
        self.track_scroll = ttk.Scrollbar(trackf, orient="vertical",
                                          command=self.track_canvas.yview)
        self.track_inner = ttk.Frame(self.track_canvas)
        self.track_inner.bind(
            "<Configure>",
            lambda *_a: self.track_canvas.configure(
                scrollregion=self.track_canvas.bbox("all")))
        slot=self.track_canvas.create_window((0, 0), window=self.track_inner,anchor="nw")
        self.track_canvas.bind("<Configure>",lambda e:self.track_canvas.itemconfigure(slot,width=e.width))
        self.track_inner.columnconfigure(2,weight=1)
        self.track_canvas.configure(yscrollcommand=self.track_scroll.set)
        self.track_canvas.grid(row=0, column=0, sticky="nsew")
        self.track_scroll.grid(row=0, column=1, sticky="ns")
        trackf.columnconfigure(0, weight=1)
        trackf.rowconfigure(0, weight=1)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.track_canvas.bind(seq, self._track_scroll)
        self.track_rows = []          # (absolute .bcstm path, BooleanVar)
        self.track_count_var = tk.StringVar(value="0 曲")
        bar = ttk.Frame(trackf)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        ttk.Button(bar, text="全選択",
                   command=lambda: self.set_all_tracks(True)).grid(
                   row=0, column=0, sticky="w")
        ttk.Button(bar, text="全解除",
                   command=lambda: self.set_all_tracks(False)).grid(
                   row=0, column=1, sticky="w")
        ttk.Button(bar, text="再スキャン",
                   command=self.refresh_tracks).grid(row=0, column=2,
                                                     sticky="w")
        ttk.Checkbutton(bar, text="未使用曲を含める", variable=self.unused_var,
                        command=self.refresh_tracks).grid(row=0, column=3, sticky="w", padx=6)

        ttk.Label(bar, textvariable=self.track_count_var).grid(
            row=0, column=4, sticky="w", padx=8)
        # Changing the input folder or title language re-lists the tracks.
        self.folder_var.trace_add("write", lambda *_a: self.refresh_tracks())
        self.language_var.trace_add("write", lambda *_a: self.refresh_tracks())
        self.refresh_tracks()

        self.status_var = tk.StringVar(value=self._ui_text("待機中 (idle)"))
        ttk.Label(frm, textvariable=self.status_var).grid(
            row=7, column=0, sticky="w", padx=6)
        self.progress = ttk.Progressbar(frm, mode="determinate")
        self.progress.grid(row=8, column=0, sticky="ew",
                           pady=6)

        logf = ttk.LabelFrame(frm, text="処理ログ", padding=6)
        logf.grid(row=9, column=0, sticky="nsew", **pad)
        logf.rowconfigure(0, weight=1)
        logf.columnconfigure(0, weight=1)
        self.log = tk.Text(logf, height=3, wrap="word", font=("Segoe UI", 9))
        self.log.grid(row=0, column=0, sticky="nsew")
        log_scroll = ttk.Scrollbar(logf, orient="vertical", command=self.log.yview)
        log_scroll.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=log_scroll.set)

        buttons = ttk.Frame(frm)
        buttons.grid(row=6, column=0, sticky="ew", padx=6, pady=(4, 0))
        self.start_btn = ttk.Button(buttons, text="変換開始",
                                    command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(buttons, text="停止", command=self.stop,
                                   state="disabled")
        self.stop_btn.pack(side="left", padx=8)

        self.rule_path = None
        self.rule_lang = naming.DEFAULT_LANGUAGE
        self.folder_var.trace_add("write", lambda *_a: self.refresh_tracks())
        self.language_var.trace_add("write", lambda *_a: self._title_language_changed())
        self._restore_user_settings()
        # Apply the persisted locale to every control at startup as well as
        # after interactive changes; this also initializes translated choices.
        self._switch_gui_language()
        self.refresh_artwork()
        self.refresh_tracks()
        self._bind_settings_persistence()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.root.after(150, self.poll)

    def _restore_user_settings(self):
        data = self._user_settings
        code = data.get("gui_language", windows_preferred_language())
        if code not in GUI_LANGUAGE_LABELS:
            code = "ja"
        self.gui_language_var.set(GUI_LANGUAGE_LABELS[code])
        self.gui_language_code = code
        track_code = data.get("track_language", "ja")
        if track_code not in gti_catalog.LANGUAGES:
            track_code = "ja"
        self.language_var.set(naming.language_label(track_code))
        self.folder_var.set(str(data.get("input_folder") or default_input_folder()))
        self.output_parent_var.set(str(data.get("output_parent") or
                                       default_output_parent()))
        self.game_code_var.set("gti")
        fmt = data.get("format", "FLAC")
        if fmt not in ffmpeg_tools.FORMATS:
            fmt = "FLAC"
        self.format_key_var.set(fmt)
        self.unmapped_var.set(False)
        self.unused_var.set(bool(data.get("include_unused", False)))
        self.effects_var.set(False)
        saved_loops = data.get("track_loops", {})
        self.track_loops = {str(k): v for k, v in saved_loops.items()
                            if isinstance(v, int) and 1 <= v <= loop_expand.MAX_REPEATS} if isinstance(saved_loops, dict) else {}
        self.artist_choice_var.set(self._metadata_preset_value(
            "artist", data.get("artist_preset", "noisycroak")))
        self.artist_custom_var.set(str(data.get("artist_custom", "")))
        self.album_choice_var.set(self._metadata_preset_value(
            "album", data.get("album_preset", "album_ja")))
        self.album_custom_var.set(str(data.get("album_custom", "")))
        self.composer_choice_var.set(self._metadata_preset_value(
            "composer", data.get("composer_preset", "composer_ja")))
        self.composer_custom_var.set(str(data.get("composer_custom", "")))
        genre = data.get("genre_preset", "soundtrack")
        genre_label = {"soundtrack": "Soundtrack", "video_game": "Video Game",
                       "custom": CUSTOM_GENRE}.get(genre, "Soundtrack")
        self.genre_choice_var.set(genre if genre in
                                  ("soundtrack", "video_game", "custom")
                                  else "soundtrack")
        self.genre_var.set(locale_text("ja", genre_label))
        self.genre_custom_var.set(str(data.get("genre_custom", "")))
        self._saved_track_selection = data.get("track_selection")
        if not isinstance(self._saved_track_selection, dict):
            selected = data.get("selected_tracks")
            self._saved_track_selection = ({p: True for p in selected}
                                           if isinstance(selected, list) else None)
        mode = data.get("loop_mode", loop_expand.DEFAULT_MODE)
        mode_source = {key: label for label, key in UI_OUTPUT_MODES}
        self.mode_var.set(mode_source.get(mode, mode_source[loop_expand.DEFAULT_MODE]))
        loop_control = data.get("loop_control", "manual")
        self.loop_control_var.set(loop_control if loop_control in ("manual", "target")
                                  else "manual")
        self.loop_minutes_var.set(str(data.get("target_minutes", "")))
        self.repeats_var.set(_setting_number(data.get("repeats"),
                               loop_expand.DEFAULT_REPEATS, 1,
                               loop_expand.MAX_REPEATS))
        self.fade_var.set(_setting_number(data.get("fade_seconds"),
                            loop_expand.DEFAULT_FADE_SECONDS, 0,
                            loop_expand.MAX_FADE_SECONDS, float))
        self.seam_var.set(_setting_number(data.get("seam_ms"),
                            loop_expand.DEFAULT_SEAM_MS, 0,
                            loop_expand.MAX_SEAM_MS, float))
        self.workers_var.set(str(_setting_number(data.get("workers"), 4, 1, 8)))
        self.artwork_mode_var.set(data.get("artwork_mode", "auto")
                                  if data.get("artwork_mode", "auto") in
                                  ("auto", "custom") else "auto")
        self.external_artwork_path = data.get("custom_artwork_path")
        audio_defaults = ffmpeg_tools.DEFAULT_SETTINGS
        audio_fields = (
            ("sample_rate", "rate", ffmpeg_tools.SAMPLE_RATE_CHOICES),
            ("channels", "channels", ffmpeg_tools.CHANNEL_CHOICES),
            ("bit_depth", "bitdepth", ffmpeg_tools.BIT_DEPTH_CHOICES.get(fmt, [])),
            ("flac_level", "flac", ffmpeg_tools.FLAC_COMPRESSION_CHOICES),
            ("mp3_bitrate", "mp3_bitrate", ffmpeg_tools.MP3_BITRATE_CHOICES),
            ("mp3_mode", "mp3_mode", ffmpeg_tools.MP3_MODE_CHOICES),
        )
        vars_by_key = {"rate": self.rate_var, "channels": self.channels_var,
                       "bitdepth": self.bitdepth_var, "flac": self.flac_level_var,
                       "mp3_bitrate": self.mp3_bitrate_var,
                       "mp3_mode": self.mp3_mode_var}
        for field, key, choices in audio_fields:
            saved = data.get(field, audio_defaults.get(field))
            if not any(value == saved for _label, value in choices):
                saved = audio_defaults.get(field)
            label = next((name for name, value in choices if value == saved), "")
            if label:
                vars_by_key[key].set(label)

    @staticmethod
    def _metadata_preset_value(kind, identifier):
        options = {
            "artist": {**ARTIST_PRESETS, "custom": CUSTOM_METADATA},
            "album": {**ALBUM_PRESETS, "custom": CUSTOM_METADATA},
            "composer": {"none": COMPOSER_NONE, "composer_ja": COMPOSERS_JA,
                         "composer_en": COMPOSERS_EN,
                         "custom": CUSTOM_METADATA},
        }
        if identifier == "noisycroak" and kind == "artist":
            identifier = "artist_ja"
        return options[kind].get(identifier, next(iter(options[kind].values())))

    def _settings_snapshot(self):
        try:
            target_minutes = parse_target_minutes(self.loop_minutes_var.get())
        except ValueError:
            target_minutes = 0.0
        return {
            "schema": 1,
            "gui_language": GUI_LANGUAGE_CODES.get(self.gui_language_var.get(), "ja"),
            "track_language": self._title_language_code(),
            "input_folder": self.folder_var.get(),
            "output_parent": self.output_parent_var.get(),
            "format": self._format_key(),
            "include_unmapped": bool(self.unmapped_var.get()),
            "include_unused": bool(self.unused_var.get()),
            "include_effects": bool(self.effects_var.get()),
            "track_loops": self.track_loops,
            "game": self.game_code_var.get(),
            "artwork_mode": self.artwork_mode_var.get(),
            "custom_artwork_path": self.external_artwork_path,
            "loop_mode": self._loop_mode_key(),
            "loop_control": self.loop_control_var.get(),
            "repeats": self._int_value(self.repeats_var.get(),
                                       loop_expand.DEFAULT_REPEATS),
            "target_minutes": target_minutes,
            "fade_seconds": self._float_value(self.fade_var.get(),
                                    loop_expand.DEFAULT_FADE_SECONDS),
            "seam_ms": self._float_value(self.seam_var.get(),
                                         loop_expand.DEFAULT_SEAM_MS,
                                         loop_expand.MAX_SEAM_MS),
            "workers": _setting_number(self.workers_var.get(), 4, 1, 8),
            "sample_rate": self._selected_choice_value(
                "rate", ffmpeg_tools.SAMPLE_RATE_CHOICES, self.rate_var, None),
            "channels": self._selected_choice_value(
                "channels", ffmpeg_tools.CHANNEL_CHOICES, self.channels_var, None),
            "bit_depth": self._selected_choice_value(
                "bitdepth", ffmpeg_tools.BIT_DEPTH_CHOICES.get(self._format_key(), []),
                self.bitdepth_var, ffmpeg_tools.DEFAULT_SETTINGS["bit_depth"]),
            "flac_level": self._selected_choice_value(
                "flac", ffmpeg_tools.FLAC_COMPRESSION_CHOICES, self.flac_level_var,
                ffmpeg_tools.DEFAULT_SETTINGS["flac_level"]),
            "mp3_bitrate": self._selected_choice_value(
                "mp3_bitrate", ffmpeg_tools.MP3_BITRATE_CHOICES,
                self.mp3_bitrate_var, ffmpeg_tools.DEFAULT_SETTINGS["mp3_bitrate"]),
            "mp3_mode": self._selected_choice_value(
                "mp3_mode", ffmpeg_tools.MP3_MODE_CHOICES,
                self.mp3_mode_var, ffmpeg_tools.DEFAULT_SETTINGS["mp3_mode"]),
            "artist_preset": self._metadata_choice_id(
                self.artist_choice_var.get(), "artist"),
            "artist_custom": self.artist_custom_var.get(),
            "album_preset": self._metadata_choice_id(
                self.album_choice_var.get(), "album"),
            "album_custom": self.album_custom_var.get(),
            "composer_preset": self._metadata_choice_id(
                self.composer_choice_var.get(), "composer"),
            "composer_custom": self.composer_custom_var.get(),
            "genre_preset": self.genre_choice_var.get(),
            "genre_custom": self.genre_custom_var.get(),
            "track_selection": {p: bool(var.get()) for p, var in self.track_rows},
        }

    def _bind_settings_persistence(self):
        variables = (
            self.folder_var, self.output_parent_var, self.game_code_var,
            self.format_key_var, self.format_var, self.language_var,
            self.gui_language_var, self.unmapped_var, self.unused_var, self.effects_var,
            self.artwork_mode_var,
            self.artwork_var, self.artist_choice_var, self.artist_custom_var,
            self.album_choice_var, self.album_custom_var, self.composer_choice_var,
            self.composer_custom_var, self.genre_var, self.genre_custom_var,
            self.genre_choice_var,
            self.rate_var, self.channels_var, self.bitdepth_var, self.flac_level_var,
            self.mp3_bitrate_var, self.mp3_mode_var, self.mode_var,
            self.loop_control_var, self.loop_control_display_var,
            self.repeats_var, self.loop_minutes_var, self.fade_var,
            self.seam_var, self.workers_var,
        )
        for variable in variables:
            variable.trace_add("write", lambda *_args: self._schedule_settings_save())

    def _schedule_settings_save(self):
        if getattr(self, "_closing", False):
            return
        pending = getattr(self, "_settings_save_after", None)
        if pending:
            try:
                self.root.after_cancel(pending)
            except tk.TclError:
                pass
        try:
            self._settings_save_after = self.root.after(300, self._save_user_settings)
        except tk.TclError:
            pass

    def _save_user_settings(self):
        self._settings_save_after = None
        try:
            path = settings_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            temp = path + ".tmp"
            with open(temp, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(self._settings_snapshot(), stream, ensure_ascii=False,
                          indent=2, allow_nan=False)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, path)
        except Exception as exc:
            if hasattr(self, "log"):
                self.log.insert("end", "設定の保存に失敗しました: %s\n" % exc)
                self.log.see("end")

    def _on_close(self):
        self._closing = True
        self.stop_ev.set()
        pending = getattr(self, "_settings_save_after", None)
        if pending:
            try:
                self.root.after_cancel(pending)
            except tk.TclError:
                pass
        self._save_user_settings()
        self.root.destroy()

    def _switch_gui_language(self, _event=None):
        """Apply translated static captions without recreating any controls.

        Values and Tk variables are intentionally untouched: the GUI language
        is independent of the selected track-title language and all settings.
        """
        self.gui_language_code = {"日本語": "ja", "English": "en",
                                  "한국어": "ko", "简体中文": "zh-CN",
                                  "繁體中文": "zh-TW"}.get(
                                      self.gui_language_var.get(), "ja")
        metadata_ids = {
            "artist": self._metadata_choice_id(self.artist_choice_var.get(), "artist"),
            "album": self._metadata_choice_id(self.album_choice_var.get(), "album"),
            "composer": self._metadata_choice_id(self.composer_choice_var.get(), "composer"),
            "genre": self.genre_choice_var.get(),
        }
        catalog = _load_locale(self.gui_language_code)
        self.detail_tabs.tab(0, text=catalog.get("音声詳細設定", "音声詳細設定"))
        self.detail_tabs.tab(1, text=catalog.get("ループ設定", "ループ設定"))
        self.artwork_none_display = catalog.get(NO_ARTWORK, NO_ARTWORK)
        auto_label = catalog.get(AUTO_ARTWORK, AUTO_ARTWORK)
        artwork_labels = [label for label, path in self.artwork_map.items()
                          if path]
        self.artwork_map[auto_label] = None
        self.artwork_map[self.artwork_none_display] = None
        self.artwork_box.configure(values=[auto_label] + artwork_labels +
                                   [self.artwork_none_display])
        if self.artwork_mode_var.get() == "auto":
            self.artwork_var.set(auto_label)
        elif self.external_artwork_path and os.path.isfile(self.external_artwork_path):
            custom_label = next((label for label, path in
                                 self.artwork_map.items()
                                 if path == self.external_artwork_path), None)
            self.artwork_var.set(custom_label or self.artwork_none_display)
        elif self.artwork_var.get() not in self.artwork_map:
            self.artwork_var.set(self.artwork_none_display)
        # Localized choices update presentation only; the processing keys and
        # numeric values are retained independently.
        format_keys = list(ffmpeg_tools.FORMATS)
        format_values = [catalog.get(key, key) for key in format_keys]
        self.format_box.configure(values=format_values)
        self.format_var.set(catalog.get(self.format_key_var.get(),
                                        self.format_key_var.get()))
        for key, choices, var in (
                ("rate", ffmpeg_tools.SAMPLE_RATE_CHOICES, self.rate_var),
                ("channels", ffmpeg_tools.CHANNEL_CHOICES, self.channels_var),
                ("bitdepth", ffmpeg_tools.BIT_DEPTH_CHOICES.get(
                    self._format_key(), []), self.bitdepth_var),
                ("flac", ffmpeg_tools.FLAC_COMPRESSION_CHOICES, self.flac_level_var),
                ("mp3_bitrate", ffmpeg_tools.MP3_BITRATE_CHOICES, self.mp3_bitrate_var),
                ("mp3_mode", ffmpeg_tools.MP3_MODE_CHOICES, self.mp3_mode_var)):
            box = self._adv_boxes[key]
            old_values = tuple(box.cget("values") or ())
            old_index = old_values.index(var.get()) if var.get() in old_values else 0
            box.configure(values=self._choice_labels(choices))
            new_values = tuple(box.cget("values") or ())
            if new_values:
                var.set(new_values[min(old_index, len(new_values) - 1)])
        genre_id = metadata_ids["genre"]
        genre_keys = ("Soundtrack", "Video Game", CUSTOM_GENRE)
        self.genre_box.configure(values=[catalog.get(k, k) for k in genre_keys])
        genre_display = {"soundtrack": "Soundtrack", "video_game": "Video Game",
                         "custom": CUSTOM_GENRE}.get(genre_id, "Soundtrack")
        self.genre_var.set(catalog.get(genre_display, genre_display))
        # Loop modes use language-independent keys in the processor; translate
        # only the combobox presentation and preserve the selected key.
        selected_mode = self._loop_mode_key()
        mode_labels = {"original": "元の音声", "expand": "イントロ＋ループ",
                       "loop_only": "ループ部分のみ"}
        mode_values = [catalog.get(mode_labels[key], mode_labels[key])
                       for key in ("original", "expand", "loop_only")]
        self.mode_box.configure(values=mode_values)
        self.mode_var.set(mode_values[("original", "expand", "loop_only").index(
            selected_mode)])
        loop_choice_key = "__loop_manual" if self.loop_control_var.get() == "manual" else "__loop_auto"
        loop_choice_values = [catalog.get("__loop_manual", "ループ回数"),
                              catalog.get("__loop_auto", "目標時間で自動")]
        self.loop_control_box.configure(values=loop_choice_values)
        self.loop_control_display_var.set(catalog.get(loop_choice_key,
                                                       "ループ回数"))
        metadata_specs = (
            ("artist", self.artist_box, self.artist_choice_var,
             ARTIST_CHOICES),
            ("album", self.album_box, self.album_choice_var,
             ALBUM_CHOICES),
            ("composer", self.composer_box, self.composer_choice_var,
             (COMPOSER_NONE, COMPOSERS_JA, COMPOSERS_EN, CUSTOM_METADATA)),
        )
        for kind, box, variable, options in metadata_specs:
            values = [catalog.get(value, value) for value in options]
            box.configure(values=values)
            chosen = metadata_ids[kind]
            original = {"artist": {**ARTIST_PRESETS, "custom": CUSTOM_METADATA},
                        "album": {**ALBUM_PRESETS, "custom": CUSTOM_METADATA},
                        "composer": {"none": COMPOSER_NONE,
                                     "composer_ja": COMPOSERS_JA,
                                     "composer_en": COMPOSERS_EN,
                                     "custom": CUSTOM_METADATA}}[kind]
            variable.set(catalog.get(original.get(chosen, options[0]),
                                     original.get(chosen, options[0])))
        for widget in self.root.winfo_children():
            self._translate_widget_tree(widget, catalog)
        self._update_metadata_state()
        self._update_genre_state()
        self._update_loop_state()
        self._update_advanced_state()
        if self.artwork_mode_var.get() == "auto":
            self.artwork_var.set(catalog.get(AUTO_ARTWORK, AUTO_ARTWORK))
        self.update_track_count()

    def _format_changed(self, _event=None):
        value = self.format_var.get()
        for code in ("ja", "en", "ko", "zh-CN", "zh-TW"):
            catalog = _load_locale(code)
            for fmt in ffmpeg_tools.FORMATS:
                if value == catalog.get(fmt, fmt):
                    self.format_key_var.set(fmt)
                    return

    def _format_key(self):
        return self.format_key_var.get()

    def _genre_id(self, value):
        if value == "custom":
            return "custom"
        for code in ("ja", "en", "ko", "zh-CN", "zh-TW"):
            catalog = _load_locale(code)
            for preset, identifier in (("Soundtrack", "soundtrack"),
                                       ("Video Game", "video_game"),
                                       (CUSTOM_GENRE, "custom")):
                if value == catalog.get(preset, preset):
                    return identifier
        return None

    def _genre_tag_value(self):
        choice = self.genre_choice_var.get()
        if choice == "soundtrack":
            return "Soundtrack"
        if choice == "video_game":
            return "Video Game"
        if choice == "custom":
            return self.genre_custom_var.get().strip() or None
        return "Soundtrack"

    def _choice_labels(self, choices):
        catalog = _load_locale(getattr(self, "gui_language_code", "ja"))
        return [catalog.get(label, label) for label, _value in choices]

    @staticmethod
    def _metadata_choice_id(value, kind):
        source = {
            "artist": {**{v: k for k, v in ARTIST_PRESETS.items()}, CUSTOM_METADATA: "custom"},
            "album": {**{v: k for k, v in ALBUM_PRESETS.items()}, CUSTOM_METADATA: "custom"},
            "composer": {COMPOSER_NONE: "none", COMPOSERS_JA: "composer_ja",
                         COMPOSERS_EN: "composer_en", CUSTOM_METADATA: "custom"},
        }[kind]
        if value in source:
            return source[value]
        for code in ("ja", "en", "ko", "zh-CN", "zh-TW"):
            catalog = _load_locale(code)
            for original, identifier in source.items():
                if value == catalog.get(original, original):
                    return identifier
        return next(iter(source.values()))

    @staticmethod
    def _translate_widget_tree(widget, catalog):
        try:
            if not hasattr(widget, "_i18n_text"):
                widget._i18n_text = widget.cget("text")
            text = widget._i18n_text
            widget.configure(text=catalog.get(text, text))
        except (tk.TclError, TypeError):
            pass
        try:
            label = widget.cget("label")
            if label in catalog:
                widget.configure(label=catalog[label])
        except (tk.TclError, TypeError):
            pass
        for child in widget.winfo_children():
            App._translate_widget_tree(child, catalog)

    @staticmethod
    def _default_label(choices, value):
        """Label of the (label, value) choice entry matching `value`."""
        for label, val in choices:
            if val == value:
                return label
        return choices[0][0] if choices else ""

    def gather_settings(self):
        """Advanced audio settings dict for ffmpeg_tools.build_encode_args."""
        s = dict(ffmpeg_tools.DEFAULT_SETTINGS)
        s["sample_rate"] = self._selected_choice_value(
            "rate", ffmpeg_tools.SAMPLE_RATE_CHOICES, self.rate_var, None)
        s["channels"] = self._selected_choice_value(
            "channels", ffmpeg_tools.CHANNEL_CHOICES, self.channels_var, None)
        s["bit_depth"] = self._selected_choice_value(
            "bitdepth", ffmpeg_tools.BIT_DEPTH_CHOICES.get(self._format_key(), []),
            self.bitdepth_var, 16)
        s["flac_level"] = self._selected_choice_value(
            "flac", ffmpeg_tools.FLAC_COMPRESSION_CHOICES, self.flac_level_var, 5)
        s["mp3_bitrate"] = self._selected_choice_value(
            "mp3_bitrate", ffmpeg_tools.MP3_BITRATE_CHOICES,
            self.mp3_bitrate_var, 320)
        s["mp3_mode"] = self._selected_choice_value(
            "mp3_mode", ffmpeg_tools.MP3_MODE_CHOICES, self.mp3_mode_var, "cbr")
        return s

    def _selected_choice_value(self, key, choices, variable, fallback):
        values = list(self._adv_boxes[key].cget("values"))
        try:
            return choices[values.index(variable.get())][1]
        except (ValueError, IndexError):
            return fallback

    def _update_advanced_state(self):
        """Enable only the advanced controls that apply to the format."""
        fmt = self._format_key()
        choices = ffmpeg_tools.BIT_DEPTH_CHOICES.get(fmt, [])
        previous = getattr(self, "_active_bitdepth_choices",
                           ffmpeg_tools.BIT_DEPTH_CHOICES.get("WAV", []))
        previous_labels = tuple(self._adv_boxes["bitdepth"].cget("values") or ())
        try:
            previous_value = previous[previous_labels.index(
                self.bitdepth_var.get())][1]
        except (ValueError, IndexError):
            previous_value = ffmpeg_tools.DEFAULT_SETTINGS["bit_depth"]
        self.bitdepth_map = dict(choices)
        labels = self._choice_labels(choices)
        box = self._adv_boxes["bitdepth"]
        box.configure(values=labels)
        if labels:
            indices = [i for i, (_label, value) in enumerate(choices)
                       if value == previous_value]
            self.bitdepth_var.set(labels[indices[0] if indices else 0])
            box.configure(state="readonly")
        else:
            self.bitdepth_var.set("")
            box.configure(state="disabled")
        self._active_bitdepth_choices = choices
        mp3 = fmt.startswith("MP3")
        self._adv_boxes["flac"].configure(
            state="readonly" if fmt == "FLAC" else "disabled")
        self._adv_boxes["mp3_bitrate"].configure(
            state="readonly" if mp3 else "disabled")
        self._adv_boxes["mp3_mode"].configure(
            state="readonly" if mp3 else "disabled")

    @staticmethod
    def _metadata_controls(parent, column, label, choice_var, custom_var,
                           choices, row=0, span=1):
        ttk.Label(parent, text=label).grid(row=row, column=column, columnspan=span, sticky="w",
                                           padx=6, pady=(1, 2))
        box = ttk.Combobox(parent, textvariable=choice_var, state="readonly",
                           values=choices, width=42)
        box.grid(row=row+1, column=column,columnspan=span, sticky="ew", padx=6, pady=2)
        entry = ttk.Entry(parent, textvariable=custom_var)
        entry.grid(row=row+2, column=column,columnspan=span, sticky="ew", padx=6, pady=2)
        entry.configure(state="disabled")
        return box, entry

    def _update_metadata_state(self):
        for kind, choice, entry in (
                ("artist", self.artist_choice_var, self.artist_entry),
                ("album", self.album_choice_var, self.album_entry),
                ("composer", self.composer_choice_var, self.composer_entry)):
            entry.configure(state="normal" if self._metadata_choice_id(
                choice.get(), kind) == "custom" else "disabled")

    def _metadata_values(self):
        def resolve(kind, choice, custom, presets, none_id=None):
            selected_id = self._metadata_choice_id(choice.get(), kind)
            if selected_id == none_id:
                return None
            if selected_id == "custom":
                value = custom.get()
            else:
                value = presets.get(selected_id)
            if value is None:
                return None
            value = value.strip()
            return value if value else None

        return {
            "artist": resolve("artist", self.artist_choice_var,
                              self.artist_custom_var,
                              ARTIST_PRESETS),
            "album": resolve("album", self.album_choice_var,
                             self.album_custom_var,
                             ALBUM_PRESETS),
            "composer": resolve("composer", self.composer_choice_var,
                                self.composer_custom_var,
                                {"composer_ja": COMPOSERS_JA,
                                 "composer_en": COMPOSERS_EN}, "none"),
        }

    def _metadata_choice_changed(self, _event=None):
        self.genre_choice_var.set(self._genre_id(self.genre_var.get()) or
                                  self.genre_choice_var.get())
        self._update_metadata_state()
        self._update_genre_state()

    def _update_genre_state(self):
        self.genre_entry.configure(state="normal" if
                                   self.genre_choice_var.get() == "custom"
                                   else "disabled")

    def _title_language_changed(self):
        self.refresh_tracks()
        if getattr(self, "artwork_mode_var", None) and \
                self.artwork_mode_var.get() == "auto":
            self._set_auto_artwork_display()

    def _set_auto_artwork_display(self):
        catalog = _load_locale(getattr(self, "gui_language_code", "ja"))
        label = catalog.get(AUTO_ARTWORK, AUTO_ARTWORK)
        self.artwork_map[label] = None
        self.artwork_var.set(label)

    def _artwork_choice_changed(self, _event=None):
        catalog = _load_locale(getattr(self, "gui_language_code", "ja"))
        selected = self.artwork_var.get()
        if selected == catalog.get(AUTO_ARTWORK, AUTO_ARTWORK):
            self.artwork_mode_var.set("auto")
            self.external_artwork_path = None
        else:
            self.artwork_mode_var.set("custom")
            path = self.artwork_map.get(selected)
            if path:
                self.external_artwork_path = path
            elif selected == self.artwork_none_display:
                self.external_artwork_path = None
        self._schedule_settings_save()

    def _automatic_artwork_path(self):
        language = self._title_language_code()
        paths = {os.path.basename(path).lower(): path for _label, path in list_artwork()}
        exact = paths.get("gti_" + language.lower() + ".png")
        fallback = paths.get("gti_ja.png")
        self._artwork_fallback = bool(not exact and fallback and language != "ja")
        self._artwork_missing = not (exact or fallback)
        return exact or fallback

    def _title_language_code(self):
        label = self.language_var.get()
        for code, name in naming.available_languages():
            if label == name:
                return "ja" if code == "jp" else code
        return naming.DEFAULT_LANGUAGE

    def _refresh_output_preview(self):
        self.output_preview_var.set(
            os.path.join(self.output_parent_var.get() or default_output_parent(),
                         "output"))

    def browse_output(self):
        parent = filedialog.askdirectory(
            initialdir=self.output_parent_var.get() or default_output_parent(),
            title=locale_text(self.gui_language_code, "出力先の親フォルダを選択"))
        if parent:
            self.output_parent_var.set(parent)

    def browse_artwork(self):
        path = filedialog.askopenfilename(
            title=locale_text(self.gui_language_code, "カバー画像を選択"),
            filetypes=[("Image files", "*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff"),
                       ("All files", "*.*")])
        if path:
            label = "外部: " + os.path.basename(path)
            self.external_artwork_path = path
            self.artwork_mode_var.set("custom")
            self.artwork_map[label] = path
            self.artwork_box.configure(values=tuple(self.artwork_box.cget("values")) + (label,))
            self.artwork_var.set(label)
            self._schedule_settings_save()

    def _loop_mode_key(self):
        """Map any localized loop-mode display label to its stable key."""
        label = self.mode_var.get()
        source = {"元の音声": "original", "イントロ＋ループ": "expand",
                  "ループ部分のみ": "loop_only"}
        for code in ("ja", "en", "ko", "zh-CN", "zh-TW"):
            catalog = _load_locale(code)
            for jp, key in source.items():
                if label == catalog.get(jp, jp):
                    return key
        return loop_expand.DEFAULT_MODE

    def _loop_control_changed(self, _event=None):
        value = self.loop_control_display_var.get()
        for code in ("ja", "en", "ko", "zh-CN", "zh-TW"):
            catalog = _load_locale(code)
            if value == catalog.get("__loop_manual", "ループ回数"):
                self.loop_control_var.set("manual")
                return
            if value == catalog.get("__loop_auto", "目標時間で自動"):
                self.loop_control_var.set("target")
                return

    def _update_loop_state(self):
        """Disable manual loop count while a positive target is active."""
        mode = self._loop_mode_key()
        state = "normal" if mode != "original" else "disabled"
        try:
            target = parse_target_minutes(self.loop_minutes_var.get())
        except ValueError:
            target = 0.0
        manual = self.loop_control_var.get() == "manual"
        if manual:
            self.repeats_label.grid()
            self.repeats_box.grid()
            self.target_label.grid_remove()
            self.loop_minutes_box.grid_remove()
        else:
            self.target_label.grid()
            self.loop_minutes_box.grid()
            self.repeats_label.grid_remove()
            self.repeats_box.grid_remove()
        self.loop_control_box.configure(state="readonly" if mode != "original"
                                        else "disabled")
        self.repeats_box.configure(state="disabled" if mode == "original" or
                                   not manual else "normal")
        for box in (self.fade_box, self.seam_box):
            box.configure(state=state)
        self.loop_minutes_box.configure(state="disabled" if mode == "original" or
                                        manual else "normal")
        catalog = _load_locale(getattr(self, "gui_language_code", "ja"))
        if mode == "original":
            note = catalog.get("__loop_original",
                "元の音声をそのまま出力します。ループ設定は適用されません。")
        else:
            mode_key = "__loop_only" if mode == "loop_only" else "__loop_expand"
            note = catalog.get(mode_key, "イントロの後にループ部分を再生します。")
            note += "\n" + catalog.get("__loop_target_active" if target > 0
                                         else "__loop_target_manual", "")
            note += " " + catalog.get("__loop_crossfade", "")
            if target > 0:
                note += " " + catalog.get("__loop_target_priority", "")
            note += " " + catalog.get("__loop_special", "")
        note += "\n" + catalog.get("__loop_unified_note", "")
        self.loop_note_var.set(note)

    def refresh_artwork(self):
        """更新 (Refresh): re-scan the artwork folder so newly added / removed
        images appear in the dropdown without restarting the app. The current
        selection is kept when the file still exists, otherwise the per-game
        default (us.* / um.*) is re-selected."""
        items = list_artwork()
        self.artwork_map = dict(items)
        if self.external_artwork_path and os.path.isfile(self.external_artwork_path):
            external_label = "外部: " + os.path.basename(self.external_artwork_path)
            self.artwork_map[external_label] = self.external_artwork_path
            items.append((external_label, self.external_artwork_path))
        catalog = _load_locale(getattr(self, "gui_language_code", "ja"))
        self.artwork_none_display = catalog.get(NO_ARTWORK, NO_ARTWORK)
        auto_label = catalog.get(AUTO_ARTWORK, AUTO_ARTWORK)
        self.artwork_map[auto_label] = None
        self.artwork_map[self.artwork_none_display] = None
        labels = [auto_label] + [label for label, _path in items] + [
            self.artwork_none_display]
        self.artwork_box.configure(values=labels)
        if self.artwork_mode_var.get() == "auto":
            self.artwork_var.set(auto_label)
        else:
            custom_path = self.external_artwork_path
            custom_label = next((label for label, path in
                                 self.artwork_map.items() if path == custom_path), None)
            self.artwork_var.set(custom_label or self.artwork_none_display)
        if hasattr(self, "log"):
            self.log.insert("end", "ジャケット画像を更新しました: %d 件 (%s)\n"
                            % (len(items), artwork_dir() or "なし"))
            self.log.see("end")

    def select_default_artwork(self):
        """Select automatic language-specific artwork mode."""
        self.artwork_mode_var.set("auto")
        self.external_artwork_path = None
        self._set_auto_artwork_display()

    def selected_artwork_path(self):
        """Absolute path of the artwork chosen in the dropdown (None if no
        valid selection)."""
        if self.artwork_mode_var.get() == "auto":
            path = self._automatic_artwork_path()
            return path if path and os.path.isfile(path) else None
        path = self.artwork_map.get(self.artwork_var.get())
        if path and os.path.isfile(path):
            return path
        return None

    def preview_artwork(self):
        """プレビュー (Preview): show the selected image in a separate window,
        scaled with its aspect ratio preserved and the filename displayed."""
        path = self.selected_artwork_path()
        if path is None:
            self._show_message("showwarning", 
                "ジャケット画像 (Artwork)",
                "選択中の画像が見つかりません。\n"
                "'更新 (Refresh)' で artwork フォルダを再スキャンしてください。")
            return
        max_w, max_h = 560, 420
        try:
            from PIL import Image, ImageTk
            img = Image.open(path)
            img.load()
            w, h = img.size
            scale = min(max_w / max(w, 1), max_h / max(h, 1), 1.0)
            shown = (max(1, int(w * scale)), max(1, int(h * scale)))
            if shown != (w, h):
                img = img.resize(shown)
            photo = ImageTk.PhotoImage(img)
        except Exception as exc:
            self._show_message("showerror", "プレビュー (Preview)",
                                 "画像を読みできませんでした:\n%s\n%s"
                                 % (path, exc))
            return
        win = tk.Toplevel(self.root)
        win.title("プレビュー — %s" % os.path.basename(path))
        ttk.Label(win, text=os.path.basename(path),
                  font=("Segoe UI", 11, "bold")).pack(padx=10, pady=(10, 2))
        ttk.Label(win, text="%d x %d px → %d x %d px (%d%%)"
                  % (w, h, shown[0], shown[1], int(round(scale * 100)))).pack(
                  padx=10)
        ttk.Label(win, text=path).pack(padx=10, pady=(2, 6))
        pic = ttk.Label(win, image=photo)
        pic.image = photo        # keep a reference so Tk does not drop the image
        pic.pack(padx=10, pady=6)
        ttk.Button(win, text="閉じる (Close)", command=win.destroy).pack(
            pady=(0, 10))

    def browse(self):
        d = filedialog.askdirectory(initialdir=self.folder_var.get())
        if d:
            self.folder_var.set(d)

    def _track_scroll(self, event):
        """Mouse-wheel scrolling for the track list (Windows delta, X11 4/5)."""
        delta = getattr(event, "delta", 0)
        if delta:
            self.track_canvas.yview_scroll(-int(delta / 120), "units")
        elif event.num == 4:
            self.track_canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self.track_canvas.yview_scroll(1, "units")

    @staticmethod
    def _int_value(value, fallback):
        try:
            return max(1, min(int(float(value)), loop_expand.MAX_REPEATS))
        except (TypeError, ValueError):
            return fallback

    @staticmethod
    def _float_value(value, fallback, cap=loop_expand.MAX_FADE_SECONDS):
        try:
            return max(0.0, min(float(value), cap))
        except (TypeError, ValueError):
            return fallback

    def refresh_tracks(self):
        """再スキャン (Rescan): list every BCSTM in the input folder with a
        checkbox. Labels use the currently selected language file (track
        number + title) so the list matches the files the batch produces, and
        checkbox states are kept when the same folder is rescanned."""
        folder = self.folder_var.get().strip()
        keep = {os.path.normcase(p): var.get()
                for p, var in getattr(self, "track_rows", [])}
        saved_tracks = getattr(self, "_saved_track_selection", None)
        if saved_tracks is not None:
            saved_tracks = {os.path.normcase(p): bool(v)
                            for p, v in saved_tracks.items()}
        for child in self.track_inner.winfo_children():
            child.destroy()
        self.track_rows = []
        for col,label in enumerate(("曲順","内部 ID","曲名","ループ設定")):
            widget=ttk.Label(self.track_inner,text=locale_text(self.gui_language_code,label))
            widget._i18n_text=label
            widget.grid(row=0,column=col,sticky="w",padx=4)

        files = []
        if folder and os.path.isdir(folder):
            files = gti_catalog.scan(folder, self.unused_var.get())

        files.sort(key=os.path.normcase)

        rules = {}
        if getattr(self, "rename_var", None) and self.rename_var.get():
            try:
                rules = load_rules(self.language_code_by_label.get(
                    self.language_var.get(), naming.DEFAULT_LANGUAGE), self.unused_var.get())[0]
            except Exception:
                rules = {}

        def track_order(path):
            rule = naming.lookup(rules, os.path.basename(path)) if rules else None
            if rule and rule[0] is not None:
                return (0, rule[0], os.path.normcase(path))
            return (1, 0, os.path.normcase(path))
        files.sort(key=track_order)

        for i, path in enumerate(files):
            default_selected = (saved_tracks.get(os.path.normcase(path), True)
                                if saved_tracks is not None else True)
            var = tk.BooleanVar(value=keep.get(os.path.normcase(path),
                                                default_selected))
            var.trace_add("write", lambda *_a: (self.update_track_count(),
                                                 self._schedule_settings_save()))
            rule = (naming.lookup(rules, os.path.basename(path))
                    if rules else None)
            if rule:
                label = "J%03d %s  [%s]" % (rule[0], rule[1],
                                           os.path.basename(path))
            else:
                label = os.path.basename(path)
            check = ttk.Checkbutton(self.track_inner, text=("J%03d" % rule[0]) if rule else "-", variable=var)
            check.grid(row=i+1, column=0, sticky="w")
            ttk.Label(self.track_inner,text=os.path.basename(path)).grid(row=i+1,column=1,sticky="w",padx=4)
            ttk.Label(self.track_inner,text=rule[1] if rule else os.path.basename(path)).grid(row=i+1,column=2,sticky="w",padx=4)
            loop_button = ttk.Button(self.track_inner, text="↻" + str(self.track_loops.get(path, "")),
                                    width=4, style="Track.TButton",
                                    command=lambda p=path: self._edit_track_loop(p))
            loop_button.grid(row=i+1, column=3, sticky="e", padx=4)
            for widget in self.track_inner.grid_slaves(row=i+1):
                widget.bind("<MouseWheel>", self._track_scroll)
            self.track_rows.append((path, var))

        self.update_track_count()
        if hasattr(self, "log"):
            self.log.insert("end", "曲リストを更新しました: %d 件 (%s)\n"
                            % (len(files), folder or "なし"))
            self.log.see("end")

    def _edit_track_loop(self, path):
        from tkinter import simpledialog
        value = simpledialog.askstring(
            "PMD GTI-Music Paradise Converter", locale_text(self.gui_language_code, "曲別ループ回数") +
            " (1–32 / blank = default)", initialvalue=str(self.track_loops.get(path, "")),
            parent=self.root)
        if value is None:
            return
        if not value.strip():
            self.track_loops.pop(path, None)
        else:
            try:
                n = int(value)
                if not 1 <= n <= loop_expand.MAX_REPEATS:
                    raise ValueError()
            except ValueError:
                self._show_message("showerror", "PMD GTI-Music Paradise Converter", "1–32")
                return
            self.track_loops[path] = n
        self.refresh_tracks()
        self._schedule_settings_save()

    def update_track_count(self):
        """表示中の選択曲数を更新します (refresh the selected-track counter)."""
        total = len(self.track_rows)
        checked = sum(1 for _path, var in self.track_rows if var.get())
        catalog = _load_locale(getattr(self, "gui_language_code", "ja"))
        template = catalog.get("__track_count", "%d / %d 曲を選択")
        self.track_count_var.set(template % (checked, total))

    def set_all_tracks(self, value):
        """全選択 / 全解除 (All / None): check or uncheck every listed track."""
        for _path, var in self.track_rows:
            var.set(value)
        self.update_track_count()


    def start(self):
        folder = self.folder_var.get()
        if not os.path.isdir(folder):
            self._show_message("showerror", "エラー (Error)",
                                 "入力フォルダが見つかりません: " + folder)
            return
        input_root = Path(folder).resolve()
        destination = (Path(self.output_parent_var.get().strip() or
                            default_output_parent()) / "output").resolve()
        if destination == input_root or input_root in destination.parents:
            self._show_message("showerror", "出力先", "出力先は入力フォルダの外に指定してください")
            return
        try:
            dependencies = runtime_tools.check_dependencies()
        except OSError as exc:
            self._show_message("showerror", "依存ツール", str(exc))
            return
        try:
            target_minutes = (parse_target_minutes(self.loop_minutes_var.get())
                              if self.loop_control_var.get() == "target" else 0.0)
        except ValueError as exc:
            self._show_message("showerror", "エラー (Error)", str(exc))
            return
        if (self._loop_mode_key() != "original" and
                self.loop_control_var.get() == "target" and target_minutes <= 0):
            self._show_message("showerror", "目標時間", "目標分数を0より大きい値で指定してください。")
            return
        try:
            workers = int(self.workers_var.get())
        except (TypeError, ValueError):
            workers = 0
        if not 1 <= workers <= 8:
            self._show_message("showerror", "エラー (Error)",
                                 "並列数は1〜8 workerで指定してください")
            return
        bcstms = gti_catalog.scan(folder, self.unused_var.get())
        # 曲の選択 (Track selection): unchecked tracks are excluded from the
        # batch entirely (the checkbox list mirrors this exact .bcstm set).
        excluded = []
        if self.track_rows:
            checked = {os.path.normcase(p)
                       for p, var in self.track_rows if var.get()}
            excluded = [p for p in bcstms
                        if os.path.normcase(p) not in checked]
            bcstms = [p for p in bcstms if os.path.normcase(p) in checked]
        if not bcstms:
            self._show_message("showinfo", 
                "入力フォルダが空です / 曲の選択",
                "入力フォルダに .bcstm ファイルが見つからないか、"
                "曲の選択がチェックされていません。\n"
                "曲の選択 (Track selection) で変換したい曲にチェックしてください。")
            return
        fmt = self._format_key()
        settings = self.gather_settings()
        encode_args = ffmpeg_tools.build_encode_args(fmt, settings)
        ffmpeg = dependencies["ffmpeg"] if encode_args else None
        rules = {}
        self.rule_path = None
        self.rule_lang = naming.DEFAULT_LANGUAGE
        if self.rename_var.get():
            key = self.language_code_by_label.get(
                self.language_var.get(), naming.DEFAULT_LANGUAGE)
            rules, self.rule_path, self.rule_lang = load_rules(key, self.unused_var.get())
            if not rules:
                self._show_message("showwarning", 
                    "曲名ファイル", "曲名ファイルに規則が見つかりませんでした")
        self.stop_ev.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.log.delete("1.0", "end")
        self.progress["value"] = 0
        self.progress["maximum"] = len(bcstms)
        # カバー画像はバッチ開始時に一度だけ確定し、全トラックで同じ画像を使う。
        self._artwork_fallback = False
        self._artwork_missing = False
        artwork_path = self.selected_artwork_path()
        # 出力構成 / ループ設定もバッチ開始時にスナップショットしておきます
        # (ワーカースレッドから GUI 変数を読まないようにするため)。
        loop_cfg = {
            "mode": self._loop_mode_key(),
            "repeats": self._int_value(self.repeats_var.get(),
                                       loop_expand.DEFAULT_REPEATS),
            "fade_seconds": self._float_value(
                self.fade_var.get(), loop_expand.DEFAULT_FADE_SECONDS),
            "seam_ms": self._float_value(
                self.seam_var.get(), loop_expand.DEFAULT_SEAM_MS,
                loop_expand.MAX_SEAM_MS),
            "target_minutes": target_minutes,
            "workers": workers,
            "excluded": len(excluded),
            "track_repeats": dict(self.track_loops),
        }
        # GUI 変数はワーカースレッドから読めません (tkinter は生成スレッド以外
        # での変数読み取りを RuntimeError にする) ため、バッチ開始時にまとめて
        # スナップショットしてワーカへ渡します。
        batch_cfg = {
            "game": "Gates to Infinity",
            "genre": self._genre_tag_value(),
            "cover": artwork_path is not None,
            "output_parent": self.output_parent_var.get().strip() or default_output_parent(),
            "artwork_fallback": bool(getattr(self, "_artwork_fallback", False)),
            "artwork_missing": bool(getattr(self, "_artwork_missing", False)),
            "rename": self.rename_var.get(),
            "unmapped": self.unmapped_var.get(),
            **self._metadata_values(),
        }
        # 直近のバッチ設定 (ログやトラブルシューティング用)。ワーカへは上の
        # dict を引数で渡すため、ワーカはこの属性を読みません。
        self._batch_cfg = batch_cfg
        self.worker = threading.Thread(
            target=self.worker_run,
            args=(folder, fmt, ffmpeg, rules, bcstms, settings, artwork_path,
                  loop_cfg, batch_cfg),
            daemon=True)
        self.worker.start()

    def stop(self):
        self.stop_ev.set()
        self.log_queue("停止を要求しました… (stop requested)")

    def worker_run(self, folder, fmt, ffmpeg, rules, bcstms, settings,
                   artwork_path=None, loop_cfg=None, batch_cfg=None):
        logf = None
        try:
            logf = open(new_log_file(), "w", encoding="utf-8")

            def emit(text):
                self.log_queue(text)
                if logf:
                    logf.write(text + "\n")
                    logf.flush()

            worker_log_events = queue.Queue()

            def drain_worker_logs():
                while True:
                    try:
                        rel, text = worker_log_events.get_nowait()
                    except queue.Empty:
                        break
                    emit("[%s] %s" % (rel, text))

            ext = ffmpeg_tools.FORMATS[fmt][0]
            encode_args = ffmpeg_tools.build_encode_args(fmt, settings)
            batch_cfg = batch_cfg or {}
            artist = batch_cfg.get("artist")
            album = batch_cfg.get("album")
            composer = batch_cfg.get("composer")
            genre = batch_cfg.get("genre") or "Soundtrack"
            # Embed artwork only when the checkbox is on; the dropdown
            # selection (artwork_path) is honoured for every track of this
            # batch instead of auto-discovering the first image.
            cover = None
            art_desc = "なし"
            if batch_cfg.get("cover", False):
                if artwork_path:
                    try:
                        cover = encode_cover(artwork_path)
                        art_desc = "%s (%s)" % (os.path.basename(artwork_path),
                                                cover[1])
                    except Exception as exc:
                        emit("[警告] 選択したジャケット画像を読みけません: "
                             "%s (%s)" % (artwork_path, exc))
                        cover = None
                if cover is None:
                    art_desc = "なし (画像を使用できません)"
            out_dir = output_dir_for(folder, batch_cfg.get("output_parent"))
            total = len(bcstms)
            max_track = max((t for (t, _s) in rules.values()), default=0)

            emit("入力フォルダ: %s" % folder)
            emit("出力フォルダ: %s" % out_dir)
            emit("検出: %d BCSTM ファイル / 出力形式: %s" % (total, fmt))
            if batch_cfg.get("artwork_fallback"):
                emit("[警告] 曲名言語のカバーが見つからないため、日本語版に切り替えました")
            elif batch_cfg.get("artwork_missing"):
                emit("[警告] 自動選択カバーが見つからないため、カバーなしで出力します")
            emit("メタデータ: アーティスト=%s / アルバム=%s / 作曲者=%s"
                 % (artist or "なし", album or "なし", composer or "なし"))
            loop_cfg = loop_cfg or {}
            if loop_cfg.get("excluded"):
                emit("曲の選択: %d 曲が選択されていないため除外します"
                     % loop_cfg["excluded"])
            mode = loop_cfg.get("mode", loop_expand.DEFAULT_MODE)
            if mode == "original":
                emit("出力構成: 元ファイルそのまま (original audio, no expansion)")
            else:
                seam_ms = loop_cfg.get("seam_ms", loop_expand.DEFAULT_SEAM_MS)
                seam_desc = ("hard cut (0 ms)" if seam_ms <= 0.0
                             else "equal-power crossfade %.0fms" % seam_ms)
                emit("出力構成: %s / ループ回数 %d / フェード %.1fs / 継ぎ目 %s"
                     % (loop_expand.mode_label(mode),
                        loop_cfg.get("repeats", 1),
                        loop_cfg.get("fade_seconds", 0.0), seam_desc))
                emit("special tracks %s はループ展開しません (original のまま)"
                     % ", ".join(str(n)
                                 for n in sorted(loop_expand.EXCLUDED_TRACKS)))
            target_minutes = float(loop_cfg.get("target_minutes", 0.0))
            workers = int(loop_cfg.get("workers", 1))
            emit("目標時間: %s / 並列数: %d worker"
                 % (("%.6g分" % target_minutes) if target_minutes else
                    "手動回数", workers))
            emit("出力設定: %s" % ffmpeg_tools.describe_settings(fmt, settings))
            emit("曲名ファイル: %s (%s) / 規則: %d 件 / カバー画像: %s"
                 % (self.rule_lang, self.rule_path or "なし", len(rules),
                    art_desc))

            # Resolve output names before starting workers. Every source that
            # would map to the same destination is rejected as a collision.
            planned = {}
            bcfg = batch_cfg or {}
            for path in bcstms:
                name = os.path.basename(path)
                rule = naming.lookup(rules, name) if rules else None
                track_no, new_stem = rule if rule else (None, None)
                if (track_no is None and not bcfg.get("unmapped", True) and
                        bcfg.get("rename", True)):
                    continue
                base = os.path.splitext(name)[0].replace(".dspadpcm", "")
                safe_stem = safe_windows_filename(new_stem) if new_stem else None
                out_name = ("J%03d %s%s" % (track_no, safe_stem, ext)
                            if track_no is not None else base + ext)
                out_path = os.path.normcase(os.path.abspath(
                    os.path.join(out_dir, out_name)))
                planned.setdefault(out_path, []).append(path)
            collisions = {out_path: paths for out_path, paths in planned.items()
                          if len(paths) > 1}
            collision_inputs = {path for paths in collisions.values()
                                for path in paths}
            for out_path, paths in collisions.items():
                emit("[失敗] 出力名が重複するため対象を除外: %s <- %s"
                     % (os.path.basename(out_path), ", ".join(
                         os.path.relpath(path, folder) for path in paths)))

            ok = failed = skipped = cancelled = 0
            done = 0
            for paths in collisions.values():
                failed += len(paths)
                done += len(paths)
            if done:
                self.msg.put(("progress", done, total))
            work_paths = [path for path in bcstms
                          if path not in collision_inputs]
            input_indices = {path: index for index, path in
                             enumerate(bcstms, start=1)}
            next_index = 0
            future_paths = {}
            stop_logged = False

            def submit_available(pool):
                nonlocal next_index
                while (next_index < len(work_paths) and
                       len(future_paths) < workers and
                       not self.stop_ev.is_set()):
                    path = work_paths[next_index]
                    next_index += 1
                    name = os.path.basename(path)
                    rel = os.path.relpath(path, folder)

                    def task(path=path, rel=rel, name=name):
                        if self.stop_ev.is_set():
                            raise InterruptedError("stopped by user")
                        def task_log(text):
                            worker_log_events.put((rel, text))
                        return self.process_one(
                            path, folder, rel, name, rules, ext, encode_args,
                            ffmpeg, artist, genre, cover, out_dir, max_track,
                            input_indices[path], task_log, loop_cfg, batch_cfg,
                            temp_dir)

                    future = pool.submit(task)
                    future_paths[future] = (path, rel, name)
                    self.msg.put(("status", done, total, name))

            with tempfile.TemporaryDirectory(prefix=".pmd_gti_ost_",
                                             dir=out_dir) as temp_dir:
                with ThreadPoolExecutor(max_workers=workers,
                                        thread_name_prefix="gti-track") as pool:
                    submit_available(pool)
                    while future_paths:
                        drain_worker_logs()
                        if self.stop_ev.is_set():
                            if not stop_logged:
                                emit("ユーザーによって停止されました (stopped by user)")
                                stop_logged = True
                            for future in tuple(future_paths):
                                future.cancel()
                        completed, _pending = wait(
                            tuple(future_paths), timeout=0.15,
                            return_when=FIRST_COMPLETED)
                        for future in completed:
                            _path, rel, _name = future_paths.pop(future)
                            if future.cancelled():
                                cancelled += 1
                            else:
                                try:
                                    result = future.result()
                                except InterruptedError:
                                    cancelled += 1
                                except Exception as exc:
                                    failed += 1
                                    emit("[失敗] %s: %s" % (rel, exc))
                                else:
                                    if result == "ok":
                                        ok += 1
                                    elif result == "skipped":
                                        skipped += 1
                            done += 1
                            self.msg.put(("progress", done, total))
                        drain_worker_logs()
                        if not self.stop_ev.is_set():
                            submit_available(pool)
                drain_worker_logs()

            if self.stop_ev.is_set():
                unsubmitted = len(work_paths) - next_index
                if unsubmitted > 0:
                    cancelled += unsubmitted
                    done += unsubmitted
                    self.msg.put(("progress", done, total))
                if not stop_logged:
                    emit("ユーザーによって停止されました (stopped by user)")

            emit("── 結果サマリー ──")
            emit("検出トラック数: %d" % total)
            emit("成功: %d / 失敗: %d / スキップ: %d / キャンセル: %d"
                 % (ok, failed, skipped, cancelled))
            if failed:
                emit("失敗したトラックは上記の [失敗] 行を確認してください")
        except Exception as exc:
            self.log_queue("致命的エラー (FATAL): %s" % exc)
        finally:
            if logf:
                logf.close()
            self.msg.put(("status", 0, 0, ""))
            self.msg.put(("buttons",))

    def process_one(self, path, folder, rel, name, rules, ext, encode_args,
                    ffmpeg, artist, genre, cover, out_dir, max_track, index,
                    emit, loop_cfg=None, batch_cfg=None, temp_dir=None):
        """Decode one BCSTM -> (optional) loop expansion -> convert -> tag ->
        verify. Returns 'ok' / 'skipped'. Raises on error."""
        rule = naming.lookup(rules, name) if rules else None
        track_no, new_stem = rule if rule else (None, None)
        identifier = naming._stem(name)
        if identifier in getattr(rules, "fallback_keys", set()):
            emit("[情報] %s: 翻訳がないため日本語の曲名を使用します" % rel)
        # GUI 変数はワーカースレッドでは読めないため start() のスナップショット
        # (batch_cfg) を使います。
        bcfg = batch_cfg or {}
        album = bcfg.get("album")
        composer = bcfg.get("composer")
        if track_no is None and not bcfg.get("unmapped", True) \
                and bcfg.get("rename", True):
            emit("[スキップ] %s: 曲名ファイルに対応する曲名がありません" % rel)
            return "skipped"

        base = os.path.splitext(name)[0].replace(".dspadpcm", "")
        title = new_stem if new_stem else base
        if track_no is not None:
            out_name = "J%03d %s%s" % (
                track_no, safe_windows_filename(new_stem), ext)
        else:
            out_name = base + ext
        out_path = os.path.join(out_dir, out_name)

        # Overwrite policy: preserve existing outputs (safe default).
        if os.path.exists(out_path):
            emit("[スキップ] %s: 出力ファイルが既に存在します -> %s"
                 % (rel, out_name))
            return "skipped"

        tmp_name = None
        candidate_path = None
        try:
            # 復号 (decode) -> 出力構成 (original / expand / loop_only) -> WAV。
            # special track (EXCLUDED_TRACKS) と ループ_flag の無いファイルは
            # 常に元の 1 回放のまま出力します。
            cfg = dict(loop_cfg or {})
            if path in cfg.get("track_repeats", {}):
                cfg["repeats"] = cfg["track_repeats"][path]
                cfg["target_minutes"] = 0
            with open(path, "rb") as src:
                info = bcstm.parse_bcstm(src.read())
            if info.get("track_count", 1) and info["track_count"] > 1:
                raise ValueError("複数トラックのBCSTMは個別出力できません")
            samples = native_gti.decode_to_samples(info, self.stop_ev)
            if not samples:
                raise ValueError("BCSTM 復号結果が空です")
            mode = cfg.get("mode", "original")
            loop_stats = None
            target_minutes = float(cfg.get("target_minutes", 0.0))
            if mode == "original":
                emit("        出力構成: 元ファイルそのまま (original)")
                if target_minutes > 0:
                    emit("        目標 %.6g分: original modeのため自動ループ対象外"
                         % target_minutes)
            elif loop_expand.is_excluded(track_no):
                emit("        special track %s: ループ展開しません (original)"
                     % track_no)
                if target_minutes > 0:
                    emit("        目標 %.6g分: special trackのため自動ループ対象外"
                         % target_minutes)
            elif not info["loop_flag"]:
                emit("        ループ_flag なし: 元ファイルそのまま (original)")
                if target_minutes > 0:
                    emit("        目標 %.6g分: ループ_flagなしのため自動設定対象外"
                         % target_minutes)
            else:
                repeats = cfg.get("repeats", loop_expand.DEFAULT_REPEATS)
                total_frames = len(samples) // max(1, int(info["channels"]))
                auto = None
                if (target_minutes > 0 and info["loop_start"] >= 0 and
                        info["loop_start"] < total_frames):
                    auto = target_loop_passes(
                        total_frames, int(info["loop_start"]),
                        int(info["sample_rate"]), mode,
                        cfg.get("seam_ms", loop_expand.DEFAULT_SEAM_MS),
                        target_minutes)
                if auto is not None:
                    repeats, estimated_frames = auto
                    emit("        目標 %.6g分 / loop pass %d / 推定 %.2f秒 "
                         "(decoded=%d frames, BCSTM num_samples=%d)"
                         % (target_minutes, repeats,
                            estimated_frames / float(info["sample_rate"]),
                            total_frames, info.get("num_samples", 0)))
                elif target_minutes > 0:
                    emit("        目標 %.6g分: loop_start/loop条件が不正か"
                         "有効な自動回数を計算できないため手動回数 %d を使用"
                         % (target_minutes, repeats))
                samples, loop_stats = loop_expand.expand(
                    samples, info["channels"], info["sample_rate"],
                    info["loop_start"],
                    repeats=repeats,
                    fade_seconds=cfg.get("fade_seconds", 0.0),
                    seam_ms=cfg.get("seam_ms", loop_expand.DEFAULT_SEAM_MS),
                    mode=mode)
            # Non-looping BCSTM never enters loop expansion (thus no fade).
            # Trim only source edge silence, before any resampling/encoding.
            samples, trim_start, trim_end = nonloop_edges.trim(
                samples, info["channels"], info["sample_rate"],
                loop_flag=bool(info["loop_flag"]), stop=self.stop_ev)
            if trim_start or trim_end:
                emit("        Non-loop silence trim: start %.3fs / end %.3fs"
                     % (trim_start / info["sample_rate"],
                        trim_end / info["sample_rate"]))
            wav_bytes = bcstm.samples_to_wav(samples, info["sample_rate"],
                                             info["channels"])
            if not wav_bytes:
                raise ValueError("WAV が空です")
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", prefix="track_",
                                              dir=temp_dir, delete=False)
            tmp.write(wav_bytes)
            tmp.close()
            tmp_name = tmp.name

            if ext == ".wav" and encode_args is None:
                candidate_path = tmp_name
            else:
                fd, candidate_path = tempfile.mkstemp(
                    suffix=ext, prefix=".pmd_gti_", dir=out_dir)
                os.close(fd)
                os.remove(candidate_path)
                ffmpeg_tools.convert_wav(ffmpeg, tmp_name, candidate_path,
                                         encode_args, self.stop_ev)
                os.remove(tmp_name)
                tmp_name = None

            if (not os.path.isfile(candidate_path) or
                    os.path.getsize(candidate_path) == 0):
                raise ValueError("出力ファイルが作成されませんでした")

            # メタデータ用コメント: ループ展開した場合はその構成も記録します。
            comment = ("Converted from BCSTM (Nintendo 3DS) "
                       "with PMD GTI-Music Paradise Converter")
            comment += "; Source ID: %s; Title status: %s" % (
                gti_catalog.canonical_id(name),
                getattr(rules, "status_by_key", {}).get(identifier, "internal-id"))
            if loop_stats and loop_stats["mode"] != "original":
                comment += "; " + loop_expand.describe(loop_stats)
            if trim_start or trim_end:
                comment += "; Non-loop edge silence removed: %d leading, %d trailing PCM frames" % (
                    trim_start, trim_end)
            tags = {
                "title": title,
                "artist": artist,
                "album": album,
                "albumartist": artist,
                "composer": composer,
                "genre": genre,
                "year": "2012",
                "disc": "1/1",
                "track": (str(bcfg["track_number"]) if bcfg.get("track_number") else
                          str(track_no) if track_no is not None else None),
                "comment": comment,
            }
            tag_backend.write_tags(candidate_path, tags,
                                   cover[0] if cover else None,
                                   cover[1] if cover else "image/png", self.stop_ev)

            problems = verify_output(candidate_path, tags, cover)
            if problems:
                raise ValueError("メタデータ検証失敗: " + "; ".join(problems))
            runtime_tools.probe_audio(candidate_path, self.stop_ev)

            if self.stop_ev.is_set():
                raise InterruptedError("stopped by user")
            try:
                self._commit_output(candidate_path, out_path)
            except FileExistsError:
                emit("[スキップ] %s: 変換中に出力ファイルが作成されました -> %s"
                     % (rel, out_name))
                return "skipped"
            candidate_path = None
            if tmp_name and os.path.exists(tmp_name):
                os.remove(tmp_name)
                tmp_name = None

            emit("[成功] %s -> %s (%d bytes)"
                 % (rel, out_name, os.path.getsize(out_path)))
            if loop_stats:
                emit("        %s" % loop_expand.describe(loop_stats))
            return "ok"
        finally:
            for temporary in (tmp_name, candidate_path):
                if temporary and os.path.exists(temporary):
                    try:
                        os.remove(temporary)
                    except OSError:
                        pass

    @staticmethod
    def _commit_output(temporary_path, out_path):
        """Atomically publish a validated file without replacing any output."""
        try:
            os.link(temporary_path, out_path)
        except FileExistsError:
            raise
        except OSError:
            # Windows rename is atomic and refuses to replace an existing file.
            # Keep a fail-closed path for filesystems without hard-link support.
            if os.name != "nt":
                raise
            os.rename(temporary_path, out_path)
            return
        os.remove(temporary_path)

    def log_queue(self, text):
        self.msg.put(text)

    def poll(self):
        while not self.msg.empty():
            item = self.msg.get()
            if isinstance(item, tuple) and item[0] == "progress":
                _, done, total = item
                self.progress["maximum"] = total
                self.progress["value"] = done
            elif isinstance(item, tuple) and item[0] == "status":
                _, done, total, name = item
                if total:
                    self.status_var.set(self._ui_text("処理中 %d/%d: %s"
                                       % (done + 1, total, name)))
                else:
                    self.status_var.set(self._ui_text("待機中 (idle)"))
            elif isinstance(item, tuple) and item[0] == "buttons":
                self.start_btn.config(state="normal")
                self.stop_btn.config(state="disabled")
            else:
                self.log.insert("end", self._ui_text(item) + "\n")
                self.log.see("end")
        self.root.after(150, self.poll)


def verify_output(out_path, tags, cover):
    """Read back metadata and confirm album title / track title / artwork.
    Returns list of problems (empty = verified). mutagen absent -> skip."""
    try:
        from mutagen import File
    except ImportError:
        return ["タグ検証ライブラリがありません"]
    f = File(out_path)
    if f is None:
        return ["mutagen が出力ファイルを開けません"]
    t = f.tags
    if t is None:
        return ["出力タグがありません"]
    problems = []

    def check(label, got, want):
        if want is not None and got != want:
            problems.append("%s: %r (期待 %r)" % (label, got, want))
        elif want is None and got:
            problems.append("%s: 不要なタグが残っています (%r)" % (label, got))

    cls = type(f).__name__
    if cls == "MP4":
        def dec(v):
            if not v:
                return None
            v = v[0]
            return v.decode("utf-8") if isinstance(v, bytes) else v
        check("album", dec(t.get("\xa9alb")), tags["album"])
        check("title", dec(t.get("\xa9nam")), tags["title"])
        check("artist", dec(t.get("\xa9ART")), tags.get("artist"))
        check("composer", dec(t.get("\xa9wrt")), tags.get("composer"))
        check("albumartist", dec(t.get("aART")), tags.get("albumartist"))
        check("genre", dec(t.get("\xa9gen")), tags.get("genre"))
        if tags.get("track"):
            check("track", str(t["trkn"][0][0]) if t.get("trkn") else None,
                  str(tags["track"]).split("/")[0])
        if cover and not t.get("covr"):
            problems.append("カバー画像がありません")
    elif hasattr(t, "getall"):                     # ID3 (MP3)
        def frame_text(fid):
            fr = t.getall(fid)
            if fr and getattr(fr[0], "text", None):
                return str(fr[0].text[0])
            return None
        check("album", frame_text("TALB"), tags["album"])
        check("title", frame_text("TIT2"), tags["title"])
        check("artist", frame_text("TPE1"), tags.get("artist"))
        check("composer", frame_text("TCOM"), tags.get("composer"))
        check("albumartist", frame_text("TPE2"), tags.get("albumartist"))
        check("genre", frame_text("TCON"), tags.get("genre"))
        check("track", frame_text("TRCK"), tags.get("track"))
        if cover and not t.getall("APIC"):
            problems.append("カバー画像がありません")
    elif hasattr(t, "get"):                        # FLAC (Vorbis comment)
        def one(key):
            v = t.get(key)
            return v[0] if v else None
        check("album", one("album"), tags["album"])
        check("title", one("title"), tags["title"])
        check("artist", one("artist"), tags.get("artist"))
        check("composer", one("composer"), tags.get("composer"))
        check("albumartist", one("albumartist"), tags.get("albumartist"))
        check("genre", one("genre"), tags.get("genre"))
        check("track", one("tracknumber") or one("track"), tags.get("track"))
        if cover and not getattr(f, "pictures", None):
            problems.append("カバー画像がありません")
    return problems


def main(initial_tab=0):
    root = tk.Tk()
    ui = App(root)
    ui.detail_tabs.select(initial_tab)
    root.mainloop()


if __name__ == "__main__":
    main()



