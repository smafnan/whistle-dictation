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

On a computer with an Intel GPU, setup also downloads the OpenVINO INT8 export of
Whisper large-v3-turbo to `whisper-large-v3-turbo-ov/` (about 0.83 GB, MIT, the same
license file). OpenVINO keeps its compiled copy of the model in `data/cache/openvino/`.

On a computer with a GPU that has a Vulkan driver, setup also downloads Cohere
Transcribe 2 Nano to `cohere-transcribe-2.0-nano/`
(`cohere-transcribe-2.0-nano-Q8_0.gguf`, about 0.53 GB). Settings → Models, or
`--download cohere`, adds the full Cohere Transcribe 2 to `cohere-transcribe-2.0/`
(`cohere-transcribe-2.0-Q8_0.gguf`, about 2.35 GB). Both are Q8_0 GGUF conversions
from the Hugging Face repositories `handy-computer/cohere-transcribe-2.0-nano-gguf`
and `handy-computer/cohere-transcribe-2.0-gguf`, licensed Apache-2.0, and run on
the GPU through transcribe.cpp. Their revisions and SHA256 are recorded in
`src/whistle_dictation/models.py` and checked before loading. The attribution is
`COHERE-NOTICE.txt`.

Setup also downloads the pinned Parakeet TDT 0.6B v3 ONNX INT8 files to
`parakeet-tdt-0.6b-v3/` (about 0.67 GB). Settings → Models can add Parakeet TDT
0.6B v2 (`parakeet-tdt-0.6b-v2/`, English) and Whisper small
(`faster-whisper-small/`). Revisions and the SHA256 of every file are recorded in
`src/whistle_dictation/models.py`. The Parakeet models are NVIDIA's,
licensed CC BY 4.0; the attribution is `PARAKEET-NOTICE.txt`. Downloaded weights and
native binaries are excluded from Git history.

The portable build bundles three models from this folder: the Cactus Whistle files,
`cohere-transcribe-2.0-nano/` and `parakeet-tdt-0.6b-v3/`. It no longer bundles
`whisper-large-v3-turbo/`, so that the release ZIP stays under GitHub's 2 GiB
limit for a release file. Every other model is downloaded in the app under
Settings → Models. `scripts\Build.ps1 -LocalModels` also puts every other model
folder found here into the build, for use on the development PC; release ZIPs
leave those out.
