# Build and reproduction / 再現手順

Windows x64, CPython 3.15.0 and PyInstaller 6.22.3 were used. Install the pinned dependencies in an isolated environment using requirements-build.txt. No game data is required to build.

1. Extract the Audio Corresponding Source ZIP into a writable directory. Follow AUDIO_BUILD_AND_LICENSES.md and the included audio_source/build_audio_ffmpeg.sh. The documented MSYS2 UCRT64 toolchain produces bin/ffmpeg.exe, bin/ffprobe.exe and bin/libmp3lame-0.dll. The shared audio archive is unchanged from the USUM review candidate.
2. Extract the Application Source ZIP. From its app_source directory run the path-sanitizing script on a copy of the reviewed original audio binaries. The script verifies both sets of hashes.

       python tools/sanitize_audio_paths.py '<original-bin>' '<new-sanitized-bin>'

   Run the following with new output and the sanitized bin directory.

       .\build_release.ps1 -AudioBin '<new-sanitized-bin>' -Destination '<new-directory>' -Python '<venv>\Scripts\python.exe'

   The script checks all three runtime hashes against audio-runtime.lock.json. Output is under dist/PMD_GTI-Music_Paradise_Converter. The process is a functional rebuild, with no claim of byte-identical application builds.
3. Keep the EXE and _internal directory together. Run the GUI and select authorized local inputs. The separate ThirdParty Python Source ZIP provides shared source snapshots and license provenance.

If a local toolchain rebuild differs from the pinned USUM binaries, use
`python tools/sanitize_audio_paths.py <original-bin> <new-sanitized-bin> --review-rebuild`
and pass `-ReviewRebuild` to build_release.ps1. This records new hashes for a separate local review build and does not establish correspondence with the candidate.

For optional local regression testing, set PMD_GTI_TEST_JP and PMD_GTI_TEST_NA to authorized sound/stream directories and PMD_GTI_TEST_WORK to a writable temporary work directory. Run the packaged EXE with --release-test-report followed by a new report path. The test creates temporary conversions and deletes its own temporary files. The normal GUI requires no test arguments. The --self-test --self-test-report options check startup and settings in isolation.

The source test tests/target_check.py checks target duration and output protection with authorized local JP inputs. Set PMD_GTI_AUDIO_BIN to the audio bin directory and the test variables above. No game files are included. 別 PC での完全一致ビルドは未検証です。
