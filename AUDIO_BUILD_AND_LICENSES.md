# Audio runtime build and licensing

The GTI candidate reuses the USUM review build of FFmpeg 9.1, ffprobe and libmp3lame-0.dll. The binaries contained absolute compiler source paths. The GTI copies have those NUL-terminated diagnostic strings replaced with length-preserving anonymous paths. No executable instructions were patched. Original and resulting SHA-256 values are in app_source/source-audio-runtime.lock.json and audio-runtime.lock.json. The audio source ZIP is the unchanged shared USUM corresponding-source archive.

After building the shared audio source, or when using the reviewed USUM binaries, run

    python tools/sanitize_audio_paths.py <original-bin> <new-sanitized-bin>

from the application source directory. The script verifies input and output hashes and never changes the original files. Use the sanitized directory for the application build. A fresh toolchain build may differ from the pinned original hashes and will require independent review. See BUILD_AND_REPRODUCE.md for the separate review-rebuild mode.

FFmpeg is an audio-only LGPL-2.1-or-later build with GPL, nonfree, networking, autodetection and assembly disabled. LAME 3.100 is a replaceable DLL under GNU Library GPL v2 or later. The build script applies the included LAME export patch. FFmpeg has no applied source patches.

Extract the audio ZIP in a writable directory. In an MSYS2 UCRT64 shell with GCC 16.2.0-4, binutils 2.47-3, make and the usual shell tools, run

    bash build_audio_ffmpeg.sh

The script is in audio_source. It produces bin/ffmpeg.exe, bin/ffprobe.exe and bin/libmp3lame-0.dll. The archive includes upstream review source archives, license texts, MSYS2 GCC and MinGW recipes and patches, runtime source and provenance. See source-provenance.json and the individual notices in the archive.

Official upstream references

- https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz
- https://sourceforge.net/projects/lame/files/lame/3.100/
- https://gcc.gnu.org/pub/gcc/releases/gcc-16.2.0/
- https://github.com/mingw-w64/mingw-w64

The FFmpeg release signature was checked against fingerprint FCF986EA15E6E293A5644F10B4322F04D67658D8 in the shared build. Source archives are review versions with media fixtures omitted. The build uses the installed MSYS2 toolchain. The Windows audio binaries import system UCRT and system DLLs. Replace the LAME DLL with a compatible modified build if desired. Cross-machine byte-identical builds have not been established.
