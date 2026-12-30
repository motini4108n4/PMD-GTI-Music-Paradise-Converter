# Third-party components

| Component | Terms and source |
| --- | --- |
| FFmpeg / ffprobe 9.1 | LGPL-2.1-or-later, audio-only build with GPL and nonfree disabled. https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz |
| LAME 3.100 | GNU Library GPL v2 or later, replaceable DLL. https://sourceforge.net/projects/lame/files/lame/3.100/ |
| MinGW-w64 / winpthreads / GCC 16.2.0 | Per-file notices, GCC runtime exception and GPLv3. Sources and recipes in the audio source ZIP. https://github.com/mingw-w64/mingw-w64 |
| Mutagen 1.48.1 | GPL-2.0-or-later. https://pypi.org/project/mutagen/ |
| CPython 3.15.0 | PSF and bundled notices. https://www.python.org/downloads/release/python-3150/ |
| Pillow 13.0.0 | HPND and bundled notices. https://pypi.org/project/Pillow/ |
| PyInstaller 6.22.3 | GPL with bootloader exception. https://pyinstaller.org/en/stable/license.html |
| vgmstream r2168 | BCSTM/DSP reference, original permission notice retained. https://github.com/vgmstream/vgmstream/tree/r2168 |

Tcl/Tk, OpenSSL, SQLite, zlib-ng, libffi, bzip2, XZ, Zstandard, mpdecimal and build dependencies have individual notices in app_source/licenses and Windows _internal/licenses. The shared third-party source ZIP includes versioned source snapshots and provenance. The audio source ZIP contains build scripts, source archives, LAME patch, toolchain recipes and original notices. See AUDIO_BUILD_AND_LICENSES.md.

No tag-cli or Gyan FFmpeg is bundled. The audio binaries derive from the reviewed local USUM build with compiler source paths anonymized in length-preserving diagnostic strings. The script and both hash sets are included. Microsoft runtime DLLs are omitted from the Windows package. Official x64 redistributable guidance is at https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist .

The title-map compilation is credited to Mochichi. Game and track names remain subject to their respective rights. No custom icon is bundled. User-selected cover images are never included in the distribution.
