# BiCE-HG horizontal swipes

This independent challenge contains 46 unmodified first-person videos of open hands, with the back of the hand toward the camera. **Every recording moves right to left in raw image space.** A single horizontal mirror makes every stroke point right, corresponding to `history_forward`. These videos test one direction and an unusual viewpoint. Report the result separately from bidirectional, front-facing tests. The two clips per participant are correlated.

## Source and license

Awfa Dakheel and Charith Abhayaratne (2026), *BiCE-HG (A bi-conditional egocentric hand gesture dataset under controlled environmental conditions)*. The University of Sheffield. [Version 2, DOI 10.15131/shef.data.32374137.v2](https://doi.org/10.15131/shef.data.32374137.v2) is available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See the [official record](https://orda.shef.ac.uk/articles/dataset/BiCE-HG_Bimanual_and_single-hand_gesture_dataset_under_Controlled_Environmental_conditions_Hand_Gesture_/32374137).

The archive is `BiCE-HG dataset upload.zip`, Figshare file 64900986. The manifest adds directions, checksums and review notes. Each media file retains the original video bytes under a shorter local name.

## Reproduce

From the project root run `python3 scripts/fetch_bice.py /path/to/bice` with Python 3.11 and curl. It fetches the selected ZIP members over HTTPS using byte ranges and checks each SHA-256 before writing a clip. Retrieval uses about 279 MB and stores about 292 MB. Re-running verifies existing files and resumes any missing downloads. Add `--verify` to check a complete set offline.

## Selection and labels

The rule in `selection.txt` was fixed before inspecting BiCE-HG frames or running any detector. It takes all 23 identities, numbered 00 through 22, in full-light sitting and low-light standing conditions. Each raw `gesture_clips/05_horizontal_swipe.mp4` is included once. No annotated overlays, mirrored duplicates or generated reversals were used.

The source README describes a left-to-right motion. Direct visual review found decreasing horizontal position in all 46 original recordings. Nine uniformly spaced frames per clip were reviewed in chronological order, with 24-frame follow-up checks for short strokes or potential ambiguity. The ground truth comes from the movement of the extended hand before any lowering or brief return, independently of detector output.

- `file` is relative to the output directory. The camera adapter mirrors each frame once.
- `label-confidence` describes the observed direction only. Ambiguous motion would leave `expected` blank. All 46 directions were clear, including the short strokes by participants 02 and 19 in low light.
- `review_early_frame` and `review_later_frame` give representative zero-based frame indices. The two x coordinates are rough visual estimates in percent of raw width, measured from the left. They are provided to audit the label, with no claim of pixel precision.
- `condition` combines lighting and posture. Changes between the two conditions cannot be attributed to lighting alone.

## Verification

There are 46 distinct SHA-256 values. All ZIP member CRC-32 values matched. Independent ffprobe decoded counts and a full FFmpeg decode with errors treated as fatal both yielded 3,062 frames, totaling 102.17 s at 29.97 fps and 3840 × 2160. The seated condition contains 1,618 frames, the standing condition 1,444. No gesture recognizer was involved in selecting or labeling this challenge.

Manifest SHA-256 is `b406383f882a8944b98ecf066fa85caac3d4f2575ffbc914839128c105259b39`.
