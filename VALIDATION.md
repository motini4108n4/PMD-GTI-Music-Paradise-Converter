# Validation / 検証記録

## Windows checks

- Built the GUI-only onedir package with CPython 3.15.0 and PyInstaller 6.22.3. The completed GTI source had no explicit numeric release version.
- The packaged EXE startup self-test passed. It covers five UI languages, six title languages, settings persistence, metadata presets and the 110/111 selection boundary.
- From the packaged GUI, two authorized local JP tracks were converted to WAV, FLAC, ALAC and MP3. Two NA tracks were converted to WAV. One and three workers produced matching decoded PCM for each tested format. Unicode tags and a synthetic user-selected cover were verified.
- A separate source-level GUI callback test checked target-duration frame counts for looping and non-looping inputs and confirmed existing output protection.
- The compiled audio paths were anonymized in the GTI copies. The conversion checks above used those final binaries. The original USUM files remain unchanged.
- The custom icon is held pending rights review. The Windows release uses the default system icon. No game audio, ROM, keys or cover artwork was packaged.

## Evidence and limits

See audit/startup.json, gui_conversion.json, target_and_protection.json, preparation.json and STATIC_AUDIT.json. FILE_HASHES.json inventories the application source and Windows tree. SHA256SUMS.txt covers the distribution ZIPs and top-level documents.

The static scan checks known private path patterns and prohibited asset extensions through nested source archives. It does not establish legal clearance. No custom icon is included; the curated title-map compilation is credited separately. No full-library export, separate-PC test or byte-identical toolchain rebuild was performed.

