import os
from pathlib import Path

root = Path(SPECPATH).resolve()
src = root / "src"
audio = Path(os.environ["PMD_GTI_AUDIO_BIN"]).resolve()
native = Path(os.environ["PMD_GTI_NATIVE_DLL"]).resolve()
a = Analysis([str(src / "gui_entry.py")], pathex=[str(src)],
    binaries=[(str(audio / n), "ffmpeg/bin") for n in
              ("ffmpeg.exe", "ffprobe.exe", "libmp3lame-0.dll")] + [(str(native), ".")],
    datas=[(str(src / "data"), "data"), (str(src / "locales"), "locales"),
           (str(root / "licenses"), "licenses")],
    hiddenimports=["PIL.ImageTk", "mutagen.wave", "mutagen.flac", "mutagen.mp3",
                   "mutagen.mp4", "mutagen.id3"], noarchive=False)
a.binaries = [x for x in a.binaries if not (
    Path(x[0]).name.lower().startswith(("api-ms-win-", "vcruntime140"))
    or Path(x[0]).name.lower() in ("ucrtbase.dll", "libmp3lame-0.dll")
       and not x[0].replace("\\", "/").lower().startswith("ffmpeg/bin/"))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PMD_GTI-Music_Paradise_Converter",
          console=False, icon="NONE", upx=False, strip=False)
bundle = COLLECT(exe, a.binaries, a.datas, name="PMD_GTI-Music_Paradise_Converter",
                 upx=False, strip=False)
