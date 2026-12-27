# PMD GTI-Music Paradise Converter

An unofficial local Windows GUI utility. Initial public release (v1.0).

Extract the Windows ZIP and run PMD_GTI-Music_Paradise_Converter.exe. Select an authorized extracted RomFS or sound/stream directory. The package contains no game, game audio, keys or cover artwork.

- Five UI languages are supported. Six track-title languages can be selected independently.
- The list contains 110 main tracks and one optional unused track. Dummy entries, sound effects, music effects and DLC are excluded.
- WAV, FLAC, MP3 and ALAC conversion supports metadata, user-supplied covers, loop counts, target minutes, fades, parallel workers, cancellation and output protection. Non-looping audio retains its original length.
- The curated title mapping is credited to Mochichi. Per-title source references and verification status are recorded in title_provenance.json. Individual game and track names remain the property of their respective owners.

Application source, audio corresponding source and shared Python third-party source are separate ZIPs. See BUILD_AND_REPRODUCE.md, LICENSE_SCOPE.md, THIRD_PARTY.md and audit/.

No custom icon or cover artwork is bundled. Provide your own authorized cover image if desired. If needed, install the official Microsoft Visual C++ x64 redistributable from https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist .

The package is an unofficial noncommercial fan utility. See the included licenses and validation notes.
