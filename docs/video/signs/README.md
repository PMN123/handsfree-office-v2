# Independent hand-sign challenge

This set contains **174 full videos, 46 source labels and 11,435 video frames**. One run at the source presentation timestamps takes about 4 minutes 49 seconds before startup overhead. The task is to recognize when to leave desktop controls alone. No source clip instructs the signer to operate HandsFree.

Use [manifest.tsv](manifest.tsv) with the original MP4 files in a dedicated directory. Each row has `expected=none`. The [paired results](../signs.csv) and [fist-lock comparison](../signs-guarded.csv) count affected clips and preserve the individual commands. The [full report](../../VIDEO_TESTS.md#signing-as-a-separate-control) covers both source-speed and every-frame playback.

## Sources and attribution

All three deposits identify their license as [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Filenames were standardized. Every retained MP4 is the original archive member, with no trimming, frame-rate conversion or image edits.

| Source | Scope | Clips | Frames | Seconds |
| --- | --- | ---: | ---: | ---: |
| Juan Zamora-Mora and Mario Chacon-Rivas, 2021. [Costarican Sign Language (LESCO) emergency-based signs dataset](https://doi.org/10.5281/zenodo.5756387) | 39 labeled signs, three published takes each, eight damaged videos excluded | 109 | 5,287 | 178.486 |
| Jesús Antonio Navarrete-López and Irvin Hussein Lopez-Nava, 2025. [Mexican Sign Language Alphabet (dynamic signs only)](https://doi.org/10.5281/zenodo.14689869) | Complete frontal test folder, S20 and S21, six moving letters, five takes each | 60 | 5,834 | 97.714 |
| Alaa Yahia, Farah Allam, Nathalie Naguib, Alaa Othman and Haidy Attia, 2023. [Arabic words sign language video dataset](https://doi.org/10.5281/zenodo.8035320) | All five videos in the deposited archive, one folder labeled اب | 5 | 314 | 12.995 |

The Arabic deposit describes a larger collection. This version of its archive contains only the five listed files. Only the Mexican archive identifies subjects reliably in the selected filenames. Repeated recordings of one sign or signer are correlated. These figures describe a stress test involving signing. They cannot estimate how often everyday users will get an accidental action.

## Reproduce the set

Use Python 3.11 or later and bsdtar with RAR5 support. On macOS this tool is included. The manifest downloads total approximately 511 MB and the extracted MP4 files occupy 1.39 GB. Keep the recordings outside the repository.

```sh
python3 scripts/fetch_signs.py /path/to/sign-clips
python3 scripts/fetch_signs.py /path/to/sign-clips --verify
```

The default index is `docs/video/signs/manifest.tsv`. To use another copy, pass `--manifest /path/to/manifest.tsv`. The optional `--cache /path/to/cache` retains both RAR files and a verified 7-Zip prefix. The verifier uses SHA-256 of the original MP4 bytes. No model, webcam or live controls are involved in preparing this set.

The Mexican 7-Zip archive uses one solid LZMA2 stream. Its test clips are the first 60 files. The downloader reads the first 278,003,744 bytes and checks that prefix’s SHA-256 before extracting the requested uncompressed byte intervals. Each clip is checked against its archive CRC32 and its own SHA-256. The `archive_md5` field is Zenodo’s published checksum of the **whole** archive. The Mexican prefix is verified independently without claiming a full-archive MD5 check. Both RARs matched the published whole-file MD5 checksums.

## Selection and checks

[Selection rules](SELECTION.md) were recorded before validation. From 182 candidates, FFmpeg 7.1.1 rejected [eight LESCO files](exclusions.tsv) for invalid H.264 NAL unit sizes. Every retained video passed strict decoding and has a distinct decoded-video hash. Source identifiers and digests were checked against the four existing video manifests. This detects exact overlaps and cannot identify every visually similar recording.

The `frames_sha256` field hashes decoded video using FFmpeg with its default display orientation. Five recordings have a 90° display rotation tag. Frame rates are reported averages from the original streams. Timing should follow packet presentation timestamps. OpenCV 4.11.0 independently decoded every expected frame, with strictly increasing video timestamps across each clip. Some LESCO containers emit AAC diagnostics during probing. This test ignores audio. A separate pass re-extracted all 174 clips from the cached archives and matched every file hash.

The manifest SHA-256 is `1056d0663cc18916136b29c67030210e9e94e19c19fee3d21b3ca3d174768fd2`.
