"""Bundled FFmpeg conversion helpers. Metadata is written by tag_backend."""
import os
import sys
import subprocess
import runtime_tools

_NO_WINDOW = (subprocess.CREATE_NO_WINDOW
              if getattr(sys, "frozen", False) or os.name == "nt" else 0)


class FFmpegError(RuntimeError):
    """ffmpeg invocation failed."""


FORMATS = {
    "WAV": (".wav", None),
    "FLAC": (".flac", ["-codec", "flac"]),
    "Apple Lossless (ALAC)": (".m4a", ["-codec", "alac"]),
    "MP3": (".mp3", ["-codec", "libmp3lame", "-b:a", "320k"]),
}

# --- 高度な設定 (advanced format settings) ----------------------------------
# Choices are (label, value) pairs so the GUI can show Japanese labels while
# passing plain values to ffmpeg. None value means "keep the source".
SAMPLE_RATE_CHOICES = [
    ("元のレート (source)", None),
    ("44100 Hz", 44100),
    ("48000 Hz", 48000),
]
CHANNEL_CHOICES = [
    ("元のチャンネル (source)", None),
    ("モノ (mono)", 1),
    ("ステレオ (stereo)", 2),
]
# ffmpeg encoders: flac -> s16/s24/s32, alac -> s16p/s32p (s32p encodes as
# 24-bit, ALAC's max), libmp3lame -> resamples to MPEG rates, WAV -> pcm 16/24/32.
BIT_DEPTH_CHOICES = {
    "WAV": [("16-bit", 16), ("24-bit", 24), ("32-bit", 32)],
    "FLAC": [("16-bit", 16), ("32-bit", 32)],
    "Apple Lossless (ALAC)": [("16-bit", 16), ("32-bit", 32)],
    "MP3": [],
}
PCM_CODECS = {16: "pcm_s16le", 24: "pcm_s24le", 32: "pcm_s32le"}
FLAC_COMPRESSION_CHOICES = [
    ("0 (最速 / fastest)", 0),
    ("1", 1),
    ("2", 2),
    ("3", 3),
    ("4", 4),
    ("5 (既定 / default)", 5),
    ("6", 6),
    ("7", 7),
    ("8 (最高圧縮 / best)", 8),
]
MP3_BITRATE_CHOICES = [
    ("128 kbps", 128),
    ("192 kbps", 192),
    ("256 kbps", 256),
    ("320 kbps", 320),
]
MP3_MODE_CHOICES = [
    ("CBR (固定ビットレート)", "cbr"),
    ("VBR 高品質 (q2)", "vbr2"),
    ("VBR 標準 (q4)", "vbr4"),
]
DEFAULT_SETTINGS = {
    "sample_rate": None,
    "channels": None,
    "bit_depth": 16,
    "flac_level": 5,
    "mp3_bitrate": 320,
    "mp3_mode": "cbr",
}


def build_encode_args(fmt, settings=None):
    """Encoder args for `fmt` honouring the advanced settings.

    Returns None when nothing has to change: WAV output is then written
    straight from the decoded 16-bit PCM (no ffmpeg needed).
    """
    s = dict(DEFAULT_SETTINGS)
    if settings:
        for key in DEFAULT_SETTINGS:
            if key in settings:
                s[key] = settings[key]
    _ext, base = FORMATS[fmt]
    args = []
    if s["sample_rate"]:
        args += ["-ar", str(int(s["sample_rate"]))]
    if s["channels"]:
        args += ["-ac", str(int(s["channels"]))]
    if fmt == "WAV":
        if not args and s["bit_depth"] == 16:
            return None
        return args + ["-codec", PCM_CODECS.get(s["bit_depth"], "pcm_s16le")]
    if fmt == "FLAC":
        # flac encoder accepts s16/s24/s32; the UI offers 16 and 32 only.
        sample_fmt = "s16" if s["bit_depth"] <= 16 else "s32"
        return args + ["-codec", "flac", "-sample_fmt", sample_fmt,
                       "-compression_level", str(int(s["flac_level"]))]
    if fmt == "Apple Lossless (ALAC)":
        # ffmpeg's ALAC encoder accepts only planar formats: s16p (16-bit)
        # and s32p (encoded as 24 bits, ALAC's maximum bit depth).
        sample_fmt = "s16p" if s["bit_depth"] <= 16 else "s32p"
        return args + ["-codec", "alac", "-sample_fmt", sample_fmt]
    if fmt.startswith("MP3"):
        # libmp3lame only supports MPEG sample rates (8/11.025/16/22.05/24/
        # 32/44.1/48 kHz); ffmpeg resamples anything else automatically.
        if s["mp3_mode"] == "cbr":
            return args + ["-codec", "libmp3lame",
                           "-b:a", "%dk" % int(s["mp3_bitrate"])]
        return args + ["-codec", "libmp3lame",
                       "-q:a", str(int(s["mp3_mode"][3:]))]
    return list(base)


def describe_settings(fmt, settings=None):
    """Human-readable one-liner for the job log."""
    s = dict(DEFAULT_SETTINGS)
    if settings:
        for key in DEFAULT_SETTINGS:
            if key in settings:
                s[key] = settings[key]
    parts = []
    if fmt.startswith("MP3"):
        if s["mp3_mode"] == "cbr":
            parts.append("%dkbps CBR" % int(s["mp3_bitrate"]))
        else:
            parts.append("VBR q%s" % s["mp3_mode"][3:])
    else:
        if fmt != "Apple Lossless (ALAC)":
            parts.append("%d-bit" % int(s["bit_depth"]))
        if fmt == "FLAC":
            parts.append("compression %d" % int(s["flac_level"]))
    if s["sample_rate"]:
        parts.append("%d Hz" % int(s["sample_rate"]))
    if s["channels"]:
        parts.append("mono" if int(s["channels"]) == 1 else "stereo")
    return ", ".join(parts) if parts else "既定 (source)"


def find_ffmpeg():
    return runtime_tools.bundled_tool("ffmpeg")


def run_ffmpeg(ffmpeg, args, should_stop=None, cwd=None):
    # Windowed (no-console) exe: without CREATE_NO_WINDOW every ffmpeg/ffprobe
    # call would pop up a console window for each converted file.
    proc = subprocess.Popen([ffmpeg] + args, cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            errors="replace",
                            creationflags=_NO_WINDOW)
    while True:
        if should_stop is not None and should_stop.is_set():
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL,
                               creationflags=_NO_WINDOW, check=False)
            elif proc.poll() is None:
                proc.terminate()
            try:
                proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
            raise InterruptedError("stopped by user")
        try:
            _stdout, stderr = proc.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            continue
    if proc.returncode != 0:
        tail = (stderr or "").strip().splitlines()
        msg = tail[-1] if tail else f"ffmpeg exit {proc.returncode}"
        raise FFmpegError(f"ffmpeg failed: {msg}")


def convert_wav(ffmpeg, wav_path, out_path, ffmpeg_args, should_stop=None):
    run_ffmpeg(ffmpeg, ["-y", "-i", wav_path] + ffmpeg_args + [out_path],
               should_stop)



