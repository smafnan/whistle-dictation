# Development guide

Whistle is a Python/Qt Windows application with one speech worker
process, which loads the selected model, and small native Win32 adapters. Read the
[architecture](ARCHITECTURE.md) for design decisions and the
[runtime findings](runtime-findings.md) for the speech API and artifact contract.
This guide covers development commands and the current packaging workflow.

## Prerequisites and setup

- Interactive Windows desktop session on AMD64 for native checks and packaging.
- 64-bit Python **3.12**, accessible through `py -3.12` or `python`.
- PowerShell and internet access for dependency/model setup.
- Microphone only for manual desktop acceptance; automated diagnostics do not
  capture live speech or deliver text to another application.

From the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1
```

The setup script creates `.venv/`, installs `requirements-dev.lock.txt`, downloads
the pinned native runtime and speech models, and runs the doctor. It requires
exactly Python 3.12, even though package metadata permits a wider interpreter range.
Use the checked setup workflow for the supported development environment.

| Option | Effect |
| --- | --- |
| `-SkipDev` | Install only `requirements.lock.txt`; omits test, lint, and packaging tools |
| `-SkipModel` | Skip model/runtime download and doctor; useful for tests using fakes |

The scripts set the source path directly, so no editable install is required.
Running `pip install` for the package alone does not provision this application's
local pinned `models/` layout; use setup or the explicit download command.

## Repository layout

| Path | Responsibility |
| --- | --- |
| `src/whistle/app.py` | Tray/UI controller and coordination of capture, recognition, and delivery |
| `src/whistle/ui.py` | Main window (string, plate, key and the page under it), first-run guide, overlay pill, settings dialog, quick check and model comparison |
| `src/whistle/theme.py` | Colour palettes (dark and light) and the stylesheet built from them |
| `src/whistle/motion.py` | The frame clock and the springs every animation uses; switches motion off for tests and for Windows' reduced-motion setting |
| `src/whistle/plate.py` | The plate of sand that fills the window: grain simulation, clearings for what stands on it, shapes the sand is asked to draw, and its widget |
| `src/whistle/brand.py` | The mark of the Sand design (a W that is a standing wave, and a full stop): geometry, the three cuts by size, the icon |
| `src/whistle/designs/` | The four designs. `base.py` says what a design is; `chrome.py`, `departures.py`, `terminal.py` and `sand.py` are the designs; `kit.py`, `marks.py` and `metal.py` hold what they share |
| `src/whistle/widgets.py` | Self-painted controls: buttons, checkboxes, the string that is the navigation and the tabs, key cap, counting numbers, history rows, page fade, title-bar tint |
| `src/whistle/session.py` | State transitions, request identity, and stale-result rejection |
| `src/whistle/audio.py` | Bounded microphone capture, resampling, silence handling, and segmentation |
| `src/whistle/engine.py` | Single worker process, shared audio transport, deadlines, and cleanup |
| `src/whistle/win32.py` | Key-combination shortcut, destination capture, caret position, Unicode input, and single-instance guard |
| `src/whistle/keyhook.py` | Single-key shortcut (hold, double-tap, tap) through a low-level keyboard hook |
| `src/whistle/language.py` | Spoken-language choice per recording and the matching style prompt |
| `src/whistle/ovwhisper.py` | Whisper large-v3-turbo on an Intel GPU through OpenVINO GenAI |
| `src/whistle/transcribecpp.py` | GGUF models (Cohere Transcribe 2 and its Nano) through transcribe.cpp on any GPU with a Vulkan driver; voice filter before decoding |
| `src/whistle/stats.py` | Word and time counters (numbers only, no text) |
| `src/whistle/config.py` | Validated settings and atomic persistence |
| `src/whistle/text.py` | Conservative cleanup and non-cascading phrase replacements |
| `src/whistle/runtime.py` | Pinned downloads, artifact verification, and local runtime environment |
| `src/whistle/models.py` | Model catalog with pinned files, download and verification; what this computer's GPU can run, the first-start choice and its fallback |
| `src/whistle/system.py` | Opt-in Windows integration: speaker mute, start with Windows and the Start menu shortcut; the app's taskbar identity |
| `tests/` | Audio, settings, formatting, state, native adapter, controller, worker, motion and sand contracts |
| `scripts/` | Verification, packaging, installer, preview, icon, and license collection helpers |
| `installer/Whistle.iss` | Inno Setup script of the Windows Setup program, built by `scripts/BuildInstaller.ps1` |
| `assets/whistle.ico` | Icon of the executable, written by `scripts/make_icon.py` |
| `Whistle.spec` | PyInstaller one-folder windowed build |
| `docs/` | User documentation, design, validation, and acceptance procedures |

`.venv/`, `.cache/`, `data/`, `models/` artifacts, `build/`, and `dist/` are generated
locally and excluded from source control. Do not add recorded speech, settings,
logs, model weights, or compiled distributions to normal source commits.

## Run locally

```powershell
.\Run.cmd
```

To start with only the tray visible:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Run.ps1 -Hidden
```

For console diagnostics or a temporary shortcut override:

```powershell
$env:PYTHONPATH = Join-Path $PWD 'src'
.\.venv\Scripts\python.exe -m whistle --hotkey Ctrl+Alt+Shift+F12
```

Choose an available combination. The override affects this launch; subsequent
settings saves use the currently loaded settings. Ordinary app launch enforces
one instance per Windows session.

## Automated checks

The combined script runs lint, the test suite, native doctor, and offscreen startup:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Test.ps1
```

For fast tests without downloaded runtime artifacts:

```powershell
.\.venv\Scripts\python.exe -m ruff check src tests scripts launcher.py
.\.venv\Scripts\python.exe -m pytest -q -m 'not integration' -p no:cacheprovider
.\.venv\Scripts\python.exe -m pip check
```

Tests use `src/` through pytest configuration. Native integration tests are marked
`integration`; they skip when their Windows runtime prerequisites are unavailable.
The real speech/shared-memory test also requires `.cache/speech-smoke.wav`, which
is not distributed as a repository fixture. A fresh checkout may therefore show
skips even after setup. Review the skip reasons rather than treating them as
equivalent to native coverage.

If reproducing the initial validation run's Windows process-creation diagnostics,
the recorded suite command disables pytest's faulthandler plugin:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -p no:faulthandler --basetemp=.cache\pytest-release
```

The [validation record](VALIDATION.md) explains the observed host diagnostic.
Passing adapter fakes and offscreen tests does not establish actual microphone
drivers, browser field identity, or native insertion compatibility.

## Native diagnostics and speech verification

```powershell
$env:PYTHONPATH = Join-Path $PWD 'src'
.\.venv\Scripts\python.exe -m whistle --doctor
.\.venv\Scripts\python.exe -m whistle --smoke-test
.\.venv\Scripts\python.exe -m whistle --transcribe .\sample.wav
```

| Command | What it checks |
| --- | --- |
| `--doctor` | Artifact verification, input enumeration, and Win32 input layout. It loads the model once, inside the speech worker (the same process type and deadlines the app uses), sends it one second of faint noise and expects empty text; no model loads in the doctor's own process, and `load_seconds` counts from the start of the worker. Without a settings file it checks the model a first start would use; while the saved model is still the app's automatic pick it checks that saved model. When such a GPU model crashes, fails or hangs while loading, it moves to the next installed model below it in the preference order, as the app does, and lists the failure under `gpu_model_warnings`. A model you chose, or a CPU model, is not replaced: its failure is the result |
| `--smoke-test` | Offscreen Qt startup, temporary `Ctrl+Alt+Shift+F24` registration, spawned worker readiness, and clean shutdown. On a first start that loads a GPU model it saves that model to `data/settings.json`, as the app does. It never starts the download a new copy makes by itself, and writes no `data/model-download.json` |
| `--transcribe` | Raw recognition of a supplied WAV of at most 30 seconds; no saved formatting/settings or insertion |
| `--download-model` | Explicit online provisioning of the pinned runtime/model into the app root |
| `--download-gpu` | Downloads the pinned GPU models this computer can run: Cohere Transcribe 2 Nano with a GPU that has a Vulkan driver, the Intel GPU Whisper model with an Intel GPU; downloads nothing and exits 0 without either |
| `--download ID` | Downloads one pinned model from the catalog, for example `cohere` for the full Cohere Transcribe 2 (2.35 GB) |

These checks do not record live audio or type into another application. Run the
synthetic multi-segment speech check separately:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\VerifySpeech.ps1
```

This uses Windows speech synthesis to create `.cache/speech-long.wav` from
`tests/fixtures/synthetic-reference.txt` without playing it. The Python verification
helper resamples, segments, transcribes, and scores it, writing aggregate results
to `.cache/speech-validation.json`. This command does not create the distinct
`speech-smoke.wav` fixture used by the integration test described above.
Synthetic speech checks decoding and boundary handling; it is not a benchmark
of the intended user's accent, microphone, or stop-to-editor latency.

For live end-to-end checks, follow [ACCEPTANCE.md](ACCEPTANCE.md), record the actual
application/device versions and outcomes, and update validation evidence separately
from automated results.

## Measure the engines

[BENCHMARKS.md](BENCHMARKS.md) holds the speed and word error rate of every engine
on the same recordings. To repeat it on another computer or with your own
recordings, write a manifest (a JSON list of `id`, `audio`, `reference` and
`language`) and run one engine per process while the computer is idle:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe scripts\benchmark_engines.py en.json de.json --recognizer turbo_gpu --output turbo_gpu.json
.\.venv\Scripts\python.exe scripts\benchmark_engines.py en.json de.json --recognizer parakeet --output parakeet.json
.\.venv\Scripts\python.exe scripts\benchmark_engines.py en.json de.json --recognizer cohere_nano --output cohere_nano.json
```

`--recognizer` takes any model id in the catalog, including `cohere` and
`cohere_nano`. Add `--spoken en de` to leave the language open between those
languages, as the app does with both ticked. The report counts recognized languages
only for engines that report one, so the two Cohere models get no language count.
The report holds numbers only. Recordings and manifests stay outside git.

`scripts\benchmark_transcribe_cpp.py` runs a GGUF speech model file through
transcribe.cpp, including files this app does not ship, such as other models from
Handy's catalog. It reads the same manifests, scores the same way and keeps the same
timing rules as `benchmark_engines.py`, but hands each clip whole to the engine,
without the app's silence gate, 28-second split or voice filter. transcribe-cpp is a
project dependency, so the script runs in the project's `.venv`:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe scripts\benchmark_transcribe_cpp.py en.json de.json --model model.gguf --device gpu --output gguf.json
```

`--device cpu` runs the model on the processor instead, and `--auto-language` leaves
the language to the model.

## See the interface without a desktop session

`scripts\preview.py` renders one picture of the home page for each design,
`docs/design-<name>.png`, on Qt's offscreen platform, and copies the picture of the
design a new copy starts in to `docs/app-preview.png`. It steps the animation clock
by hand, in Sand past the opening in which the sand draws the mark, so the pictures
show the window as it looks in use. Name designs after the script to render only those. Set `WHISTLE_MOTION=off` to run the app itself without animation; turning
off *Animation effects* in Windows does the same.

## Build the portable application

After full setup and successful checks:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Build.ps1
```

The output is `dist/Whistle/Whistle.exe` with supporting files.
The build script copies three models from the project's `models/` folder: Cactus Whistle
with its runtime (17 MB), Cohere Transcribe 2 Nano (0.53 GB, GPU) and Parakeet TDT
0.6B v3 (0.67 GB, CPU). It stops and names the download command when one of them
is missing. CPU Whisper large-v3-turbo (1.62 GB) is no longer bundled, so that the
release ZIP stays under GitHub's 2 GiB limit for a release file; every other model
is downloaded in the app under Settings → Models. The script also copies the
portable README, detailed documentation, third-party notice, and collected
dependency licenses. The spec uses a windowed one-folder build; keep the complete
output directory together. Build on the intended platform rather than treating
this as a cross-compilation workflow. The validated output is Windows AMD64 and
currently unsigned.

To use the build on the development PC without downloading models again, add
`-LocalModels`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Build.ps1 -LocalModels
```

It hard-links every other model folder found in the project's `models\` into the
build, or copies the files where a hard link cannot be made. `PackageRelease.ps1`
leaves those models out of the release ZIP.

The executable's icon is `assets/whistle.ico`, named in the spec. It is generated
from the mark of the design a new copy starts in (`designs.DEFAULT`), the same
drawing the tray icon uses in that design. After changing that drawing or the
default design, write the file again and rebuild:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe scripts\make_icon.py
```

The portable app resolves its root beside the executable and keeps its `data/`
folder and downloaded models there. `Build.ps1` refuses to run while the app is
running from `dist\Whistle`. It keeps the `data` folder and the models of
an existing build across a rebuild: it moves them aside to
`dist\Whistle.kept` and puts them back. If an interrupted build leaves
that folder behind, the next build stops until its `data` and `models` folders are
moved back and the empty folder is deleted. Source settings and logs are not
copied into a build, and `PackageRelease.ps1` leaves `data/` out of the archive.

Create the distributable ZIP and checksum file with:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\PackageRelease.ps1
```

The script reads the project version and writes
`releases/Whistle-v<version>-windows-x64.zip` plus `releases/SHA256SUMS.txt`
for this version. It checks the AMD64 manifest and required files, keeps the
complete portable folder layout, and excludes `data/`, logs, WAV files, and
common sensitive file types. Under `models/` it ships only the three bundled
models: Cactus Whistle with its runtime and manifest, Cohere Transcribe 2 Nano and
Parakeet TDT 0.6B v3. Models added with `-LocalModels` or downloaded by running
the build (for example Cohere Transcribe 2 from Settings → Models) are left out
and listed. The required files include the bundled model files, the Cohere
Transcribe licence and notice, the transcribe.cpp native library, its Vulkan
backend, the `entry_points.txt` it is found by, and its licence. The script prints
the size of the ZIP and warns when it is 2 GiB or larger, because GitHub does not
accept a release file of that size. The warning does not stop the script, so read
the printed size. Generated archives belong in release assets rather
than source commits. Review the actual archive contents before uploading it.

Build the Setup program from that ZIP with:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\BuildInstaller.ps1
```

The script needs Inno Setup 6 (`ISCC.exe`; pass `-Compiler` when it is not in a
usual place). It checks the ZIP against `releases/SHA256SUMS.txt`, unpacks it under
`.cache/installer`, draws Setup's two pictures with `scripts/make_installer_art.py`
and compiles `installer/Whistle.iss` into
`releases/Whistle-v<version>-windows-x64-setup.exe`, with a `.sha256` file beside
it. Setup installs for the current user only, because the app writes `data/` and
`models/` beside its program file. The names it shares with the app (the Run value,
the Start menu entry and the instance mutex) are defined at the top of the script
and must stay equal to those in `src/whistle/system.py` and `src/whistle/win32.py`.
`-NoRunningCheck` builds a twin that installs while Whistle runs, for trying the
installer on a PC where the app is in use; it is never published. The checks a
Setup program must pass are listed in [RELEASE_PROCESS.md](RELEASE_PROCESS.md).

Validate the packaged build's startup, local artifact load, and clean shutdown
in addition to source tests. For a release, also run the target-application and
live-microphone checks appropriate to the release claims. The initial packaged
doctor and offscreen smoke results are documented in [VALIDATION.md](VALIDATION.md);
they do not establish the outstanding desktop acceptance rows.

## Preserve the implementation boundaries

- Keep the native model on one serialized worker process. Do not call it from the
  GUI thread or concurrently initialize other Needle models in the same worker.
- Bind results to request IDs and retain cancellation/focus checks through delivery.
- Own and release shared audio in the parent on success, error, cancellation,
  timeout, and shutdown. Metadata queues must not carry the large audio arrays.
- Keep microphone callbacks bounded; perform device stop/close from controller code.
- Preserve the clipboard during automatic insertion and do not silently retry
  partial delivery, reactivate a destination, or synthesize submit commands.
- Keep normal logs free of transcripts, samples, dictionary entries, and window titles.
- Update runtime revisions and expected hashes together only after inspecting the
  upstream artifact and rerunning native checks.

See the architecture for the reasoning behind these contracts. Add focused tests
for changed behavior, especially lifecycle or native boundaries, and avoid tests
that merely duplicate implementation details.

## Documentation and version maintenance

The package version is declared in `pyproject.toml` and
`src/whistle/__init__.py`. Keep them aligned with the release tag and
release notes. Document behavior that users can actually exercise, and distinguish
automated contracts, synthetic speech, and manual desktop evidence.

When changing settings, command-line flags, dependencies, or packaging, update
the relevant user/development instructions and examples. Historical benchmark
and executable hashes in the validation record describe that specific build;
record new measurements instead of carrying them forward as unqualified claims.

Third-party components retain their own terms. Review [THIRD_PARTY.md](../THIRD_PARTY.md)
and the collected license resources when preparing a portable distribution.
