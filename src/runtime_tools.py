"""Resolve only bundled executables. Never search PATH or user-configured paths."""
import json
import os
from pathlib import Path
import subprocess
import sys


def tool_root():
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[1]


def bundled_tool(name):
    relative = {"ffmpeg": "ffmpeg/bin/ffmpeg.exe", "ffprobe": "ffmpeg/bin/ffprobe.exe",
                "lame": "ffmpeg/bin/libmp3lame-0.dll"}[name]
    if not getattr(sys, "frozen", False) and os.environ.get("PMD_GTI_AUDIO_BIN"):
        path = Path(os.environ["PMD_GTI_AUDIO_BIN"]) / Path(relative).name
        if not path.is_file():
            raise FileNotFoundError(f"Missing audio runtime: {path}")
        return str(path)
    path = tool_root() / relative
    if not path.is_file():
        raise FileNotFoundError(f"同梱の {name} が見つかりません。配布フォルダを確認してください。\n{path}")
    return str(path)


def check_dependencies():
    return {name: bundled_tool(name) for name in ("ffmpeg", "ffprobe", "lame")}


def probe_audio(path, stop=None):
    if stop and stop.is_set():
        raise InterruptedError("stopped by user")
    proc = subprocess.run([bundled_tool("ffprobe"), "-v", "error", "-select_streams", "a:0",
                           "-show_entries", "stream=codec_name,sample_rate,channels,duration",
                           "-of", "json", str(path)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode:
        raise ValueError("ffprobe: " + (proc.stderr.strip() or str(proc.returncode)))
    streams = json.loads(proc.stdout).get("streams", [])
    if not streams or int(streams[0].get("channels", 0)) < 1 or int(streams[0].get("sample_rate", 0)) < 1:
        raise ValueError("ffprobe: 有効な音声ストリームがありません")
    if stop and stop.is_set():
        raise InterruptedError("stopped by user")
    return streams[0]
