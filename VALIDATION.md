# Validation (V1.2.1; V1.1 decoder measurements retained)

## Performance

Windows x64; CPython 3.15.0, PyInstaller 6.22.3. The following single-run measurements use the same ALAC configuration and local regional inputs. The Python-versus-native comparison used the same pipeline with only the decoder changed.

| Region | Decoder | Workers | Tracks | Time |
| --- | --- | ---: | ---: | ---: |
| JP | Python | 4 | 111 | 126.999 s |
| JP | Native | 4 | 111 | 15.517 s |
| JP | Native | 8 | 111 | 20.205 s |
| NA | Native | 4 | 111 | 21.497 s |

All 444 output-file hashes, decoded PCM, duration, sample rate, channels, title, track number and metadata matched the earlier validated V1.0 output. The default remains four workers.

The initial V1.1 packaged GUI completed all 111 JP and 111 NA ALAC conversions with four workers in 14.807 and 14.842 s respectively. The unified-layout build repeated the same full-library comparison in 26.231 and 28.178 s, respectively. All 222 files in each GUI run matched the V1.0 reference file hashes and names. Timing varies with concurrent workload, hardware and settings; these individual results are not guaranteed speeds.

## Regression tests

- Packaged startup, native ABI, five UI languages, six title languages, saved settings, metadata presets and 110/111 selection boundary.
- Thirty packaged GUI conversions: JP WAV/FLAC/ALAC/MP3 and NA WAV with one and three workers; decoded PCM and metadata, including a synthetic cover, matched within each comparison. Target duration and output protection were checked separately.
- Twenty synthetic DSP multichannel, padding, partial-block, history, cancellation and PCM8/16 cases; missing DLL Python fallback matched PCM.
- Ten synthetic non-loop edge cases; both local regional inputs tested for all six non-loop tracks. Tracks 103, 104 and 109 were shortened by exactly 32720, 15764 and 18067 trailing PCM frames (24 kHz). Forty direct pipeline conversions across four formats passed title/track number, channel/rate, no-overwrite and exact lossless PCM checks.
- The revised layout passed five UI-language checks, 111-track selection, composer presets and unchanged artist/album defaults.

## Reproduction and limits

See BUILD_AND_REPRODUCE.md and the application source tests. Run tests/nonloop_edges_check.py with Python 3.15 and the listed dependencies, setting GTI_NONLOOP_ROMFS_ROOT to the authorized parent directory of the regional inputs, GTI_NONLOOP_QA to a new output directory, and PMD_GTI_AUDIO_BIN to the matching bundled FFmpeg runtime. Source game data, audio, keys and artwork are not supplied. No separate-PC or byte-identical toolchain rebuild has been verified. See THIRD_PARTY.md for dependencies and licenses; SHA256SUMS.txt covers the distribution archives. The included audit/validation_summary.json records the anonymous test results, not raw workstation logs.

## Release year metadata regression

Five representative regional conversions retained PCM and all preceding tags. FLAC contains DATE=2012 and YEAR=2012. WAV, MP3 and ALAC remain byte-identical to the preceding release.
