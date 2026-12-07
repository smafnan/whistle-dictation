# Third-party components

This app uses the installed package versions in `requirements.lock.txt`.
The project's own source is [MIT licensed](LICENSE). That license does not replace
the licenses of the model, runtime, Qt, or other dependencies.
The portable build retains separate native Qt and Whistle libraries and includes
dependency license resources in `licenses/`. Upstream components retain their
own copyrights and license terms.

| Component | Role | Upstream |
| --- | --- | --- |
| Whisper large-v3-turbo checkpoint | Local CPU speech recognition; revision `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf` | https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo |
| OpenAI Whisper model license | MIT terms for the source model from which the Turbo checkpoint is derived | https://github.com/openai/whisper |
| faster-whisper / CTranslate2 | Whisper model execution | https://github.com/SYSTRAN/faster-whisper ; https://github.com/OpenNMT/CTranslate2 |
| PyAV / FFmpeg | Local WAV decoding | https://github.com/PyAV-Org/PyAV |
| ONNX Runtime / Silero VAD | Local voice activity detection | https://github.com/microsoft/onnxruntime ; https://github.com/snakers4/silero-vad |
| Hugging Face Hub / Tokenizers | Pinned model download during setup and text tokenization | https://github.com/huggingface/huggingface_hub ; https://github.com/huggingface/tokenizers |
| CPython | Bundled Python interpreter and standard library | https://www.python.org/ ; https://docs.python.org/3/license.html |
| Cactus Needle / Whistle | Speech API, native CPU runtime and model weights | https://github.com/cactus-compute/needle ; https://huggingface.co/Cactus-Compute/whistle |
| PySide6 / Qt | Window, tray and indicator | https://doc.qt.io/qtforpython-6/ |
| NumPy | Audio arrays and segmentation | https://numpy.org/ |
| python-sounddevice / PortAudio | Microphone capture | https://python-sounddevice.readthedocs.io/ |
| python-soxr / libsoxr | Sample-rate conversion | https://python-soxr.readthedocs.io/ |
| PyInstaller | Packaging and bundled executable bootloader | https://pyinstaller.org/ |

`scripts/collect_licenses.py` copies the interpreter license, installed dependency
and PyInstaller license files, the Whistle Apache-2.0 text, and the Whisper Turbo
MIT text into the distribution. The source package and
model revisions are recorded in `models/manifest.json` and the architecture docs.
