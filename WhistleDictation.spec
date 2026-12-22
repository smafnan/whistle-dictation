# Portable one-folder Windows build. Model/DLL are copied beside the exe by Build.ps1.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files

project = Path(SPECPATH)
all_binaries = []
all_datas = collect_data_files('_sounddevice_data')
all_hiddenimports = ['needle.agent.whistle', 'needle.agent.fetch', 'soxr', 'sounddevice', '_cffi_backend']
for package in ('faster_whisper', 'ctranslate2', 'tokenizers', 'av', 'onnxruntime', 'onnx_asr',
                'openvino', 'openvino_genai', 'openvino_tokenizers',
                'transcribe_cpp', 'transcribe_cpp_native'):
    package_datas, package_binaries, package_hiddenimports = collect_all(package)
    all_datas.extend(package_datas)
    all_binaries.extend(package_binaries)
    all_hiddenimports.extend(package_hiddenimports)

analysis = Analysis(
    [str(project / 'launcher.py')],
    pathex=[str(project / 'src')],
    binaries=all_binaries,
    datas=all_datas,
    hiddenimports=all_hiddenimports,
    hookspath=[], hooksconfig={}, runtime_hooks=[],
    # openvino_telemetry is never imported: ovwhisper.py blocks it before loading OpenVINO.
    excludes=['jax', 'jaxlib', 'torch', 'tensorflow', 'matplotlib', 'needle.model', 'pytest', 'pygments',
              'openvino_telemetry'],
    noarchive=False,
)
archive = PYZ(analysis.pure)
executable = EXE(archive, analysis.scripts, [], exclude_binaries=True,
                 name='WhistleDictation', debug=False, bootloader_ignore_signals=False,
                 strip=False, upx=False, console=False, disable_windowed_traceback=False,
                 icon=str(project / 'assets' / 'whistle.ico'))
collection = COLLECT(executable, analysis.binaries, analysis.datas,
                     strip=False, upx=False, name='WhistleDictation')
