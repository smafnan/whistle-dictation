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
| Parakeet TDT 0.6B v3 and v2 (NVIDIA), ONNX INT8 exports | Local CPU speech recognition; CC BY 4.0; revisions in `models.py`; see `models/PARAKEET-NOTICE.txt` | https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3 ; https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx ; https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx |
| Whisper small (OpenAI), CTranslate2 conversion | Optional download; MIT; revision `536b0662742c02347bc0e980a01041f333bce120` | https://huggingface.co/Systran/faster-whisper-small |
| Ollama or another OpenAI-compatible server | Optional AI clean-up; not bundled, installed and run separately by the user | https://ollama.com/ |
| onnx-asr | Parakeet model execution with ONNX Runtime (MIT) | https://github.com/istupakov/onnx-asr |
| Handy | Vocabulary near-miss matching and filler-word lists in `src/whistle_dictation/correction.py` are ported from Handy (MIT; notice below) | https://github.com/cjpais/Handy |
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
and PyInstaller license files, the Whistle Apache-2.0 text, the Whisper Turbo
MIT text and the Parakeet CC BY 4.0 attribution notice into the distribution. The source package and
model revisions are recorded in `models/manifest.json` and the architecture docs.

## Handy MIT notice

The vocabulary correction and filler removal in `src/whistle_dictation/correction.py`
are a Python port of `src-tauri/src/audio_toolkit/text.rs` from Handy, with one
deliberate change described in that module.

```text
MIT License

Copyright (c) 2025 CJ Pais

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
