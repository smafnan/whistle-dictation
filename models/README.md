Setup downloads `whistle.cact` and the Windows Needle3 speech runtime into this folder.
`manifest.json` records immutable upstream revisions and checksums. The app verifies
model and DLL hashes against constants in `runtime.py` before loading native code.
The model is Apache-2.0. See https://huggingface.co/Cactus-Compute/whistle and
https://github.com/cactus-compute/needle/blob/main/LICENSE for upstream licensing.
Do not replace these artifacts with a custom model without updating the compatibility
and integrity checks deliberately. No fine-tuned checkpoint is supplied in this version.

Setup also downloads the pinned Whisper large-v3-turbo CTranslate2 model to
`whisper-large-v3-turbo/`. Its model files are approximately 1.62 GB; its revision
and `model.bin` SHA256 are recorded in `src/whistle_dictation/whisper.py`. The
checkpoint's MIT license is `WHISPER-MIT-LICENSE.txt`. Downloaded weights and
native binaries are excluded from Git history.
