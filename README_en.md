# PMD GTI-Music Paradise Converter V1.2.1

**V1.2.1:** Adds the standard FLAC DATE field (2012), retaining YEAR. Other formats and audio are unchanged.

An unofficial local Windows GUI utility. Version 1.2.1.

Extract the Windows ZIP and run PMD_GTI-Music_Paradise_Converter.exe. Select an authorized extracted RomFS or sound/stream directory. The package contains no game, game audio, keys or cover artwork.

- Five UI languages are supported. Six track-title languages can be selected independently.
- The list contains 110 main tracks and one optional unused track. Dummy entries, sound effects, music effects and DLC are excluded.
- WAV, FLAC, MP3 and ALAC conversion supports metadata, user-supplied covers, loop counts, target minutes, fades, parallel workers, cancellation and output protection. Non-looping tracks retain their content; qualifying long edge silence is shortened as described below.
- I created the curated title mapping. Per-title source references and verification status are recorded in title_provenance.json. Individual game and track names remain the property of their respective owners.

Application source, audio corresponding source and shared Python third-party source are separate ZIPs. See BUILD_AND_REPRODUCE.md, LICENSE_SCOPE.md, THIRD_PARTY.md and VALIDATION.md.

No custom icon or cover artwork is bundled. Provide your own authorized cover image if desired. If needed, install the official Microsoft Visual C++ x64 redistributable from https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist .

The package is an unofficial noncommercial fan utility. See the included licenses and validation notes.


### Non-looping tracks

No fade-out is applied to non-looping tracks. A continuous quiet run at the beginning or end of at least 1 second is shortened to 0.5 seconds (all PCM16 channels at absolute amplitude <=32, about -60.2 dBFS). Fully quiet tracks, internal pauses, and looped tracks remain untouched. Trimming uses exact PCM frames before encoding/resampling.

## Changes in V1.2

The window layout and track selection table have been unified with the other tools. Conversion settings, track list and metadata settings are unchanged.

## Performance

V1.1 adds a shared native DSP-ADPCM decoder, with the previous Python decoder retained as fallback. The default remains four workers. No change to track order, titles, tags, or audio quality. See VALIDATION.md and THIRD_PARTY.md.

The default genre is Soundtrack in every UI language. The Japanese and English composer presets use the game-wide music credits, Keisuke Ito,Yasuhiro Kawagoe ([noisycroak](https://www.noisycroak.co.jp/works/product/pokedan_maguna.html)). These do not identify each track's individual composer. A custom value or no composer tag may also be selected.


[Build from source / 対応ソースとビルド手順](BUILD_FROM_REPOSITORY.md) · [v1.2.1 release](https://github.com/motini4108n4/PMD-GTI-Music-Paradise-Converter/releases/tag/v1.2.1)


