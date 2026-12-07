Setup downloads `whistle.cact` and the Windows Needle3 speech runtime into this folder.
`manifest.json` records immutable upstream revisions and checksums. The app verifies
model and DLL hashes against constants in `runtime.py` before loading native code.
The model is Apache-2.0. See https://huggingface.co/Cactus-Compute/whistle and
https://github.com/cactus-compute/needle/blob/main/LICENSE for upstream licensing.
Do not replace these artifacts with a custom model without updating the compatibility
and integrity checks deliberately. No fine-tuned checkpoint is supplied in this version.

Setup also downloads the pinned Whisper large-v3-turbo CTranslate2 model to
`whisper-large-v3-turbo/`. Its model files are approximately 1.62 GB; its revision
and file hashes are recorded in `src/whistle_dictation/models.py`. The
checkpoint's MIT license is `WHISPER-MIT-LICENSE.txt`.

Setup also downloads the pinned Parakeet TDT 0.6B v3 ONNX INT8 files to
`parakeet-tdt-0.6b-v3/` (about 0.67 GB). Settings → Models can add Parakeet TDT
0.6B v2 (`parakeet-tdt-0.6b-v2/`, English) and Whisper small
(`faster-whisper-small/`). Revisions and the SHA256 of every file are recorded in
`src/whistle_dictation/models.py`. The Parakeet models are NVIDIA's,
licensed CC BY 4.0; the attribution is `PARAKEET-NOTICE.txt`. Downloaded weights and
native binaries are excluded from Git history.
