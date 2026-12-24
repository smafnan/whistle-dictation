# Whistle

Local speech-to-text for Windows with one key. Click a textbox, hold **Right Ctrl**,
speak, and let go: the words are written where the cursor is. Double-tap the key to
dictate hands-free, sentence by sentence. Tick the languages you speak (for example
English and German) and each dictation is written in the language you used, with
the same key and no switching.

Speech is recognized on your computer. On a graphics processor with a Vulkan driver,
Cohere Transcribe 2 Nano answers in about 0.1 to 0.2 seconds, and Cohere
Transcribe 2 in about 0.2 to 0.5 seconds with about half the errors of Whisper
large-v3-turbo on the German audiobook clips in the [benchmarks](docs/BENCHMARKS.md).
Both were measured on a laptop with an Intel Arc GPU, the only GPU tried so far.
Whisper large-v3-turbo runs on an Intel GPU or on the CPU, and Parakeet (several
times faster on a CPU), Whisper small (which can translate) and the compact Cactus
Whistle model are available in Settings.

**Version 0.8.2 · Experimental · Windows AMD64**

Download the Windows release from the **Releases** page of this repository
· [User guide](docs/USER_GUIDE.md)
· [Report a problem](docs/TROUBLESHOOTING.md#report-a-problem)

![Whistle in the Sand design: gold sand on a night plate](docs/app-preview.png)

Four designs come with the app. A new copy starts in **Sand**, shown above, and
**Design** in the window switches to the other three:

| Chrome | Departures | Terminal |
| --- | --- | --- |
| ![Chrome: one word in polished chrome](docs/design-chrome.png) | ![Departures: a split-flap board](docs/design-departures.png) | ![Terminal: an airport sign in emerald](docs/design-terminal.png) |

## What it does

- One key of your choice (Right Ctrl by default, picked by pressing it) or a key
  combination: hold to talk, double-tap for hands-free, Escape cancels.
- Hands-free dictation that writes each sentence when you pause and keeps listening.
- Several languages at once: each dictation is written in the language spoken.
- Eight offline models with in-app, checksum-verified downloads, including Cohere
  Transcribe 2 and Cohere Transcribe 2 Nano on a GPU and Whisper large-v3-turbo on
  an Intel GPU, and **Compare models**, which scores every downloaded model on
  sentences you read.
- An overlay pill that shows listening, hands-free, writing and inserted with a
  live level, warns about a quiet or clipping microphone, and never takes focus.
- **Quick check**: tests your key, the microphone, and typing and pasting into a text
  field, and tells you which works on your PC.
- Four designs, each with its own window, pill, tray icon and mark: **Sand** (gold
  sand on a night plate, arranged by your voice, in dark or light), in which a new
  copy starts, **Chrome** (one word in polished chrome says what the app is doing),
  **Departures** (a split-flap board that turns your words over letter by letter)
  and **Terminal** (an airport sign in emerald). A first-run guide; local
  statistics (numbers only).
- Measured speed and accuracy of every engine: [docs/BENCHMARKS.md](docs/BENCHMARKS.md).
- Personal dictionary with near-miss correction, filler-word removal, exact
  replacements, and optional AI clean-up through a local (Ollama) or online model.
- History of recent dictations; re-transcribe any of them with another model.
- Text typed into the focused field after checking it did not change; optional
  paste (clipboard restored, kept out of Win+V history), copy-only, and
  Enter / Ctrl+Enter. **Alt+Shift+Z** writes the last dictation again.
- Optional start with Windows, optional Start menu entry, always-open microphone
  with 0.3 s pre-roll, speaker muting while recording, idle model unloading, sound
  themes, and command-line control.

All recognizers run speech locally. The portable release bundles three models:
Cactus Whistle (17 MB), Cohere Transcribe 2 Nano (about 0.53 GB, for a GPU) and Parakeet
TDT 0.6B v3 (about 0.67 GB, for the CPU). Whisper Turbo for the CPU (about 1.62 GB)
is no longer bundled, so that the ZIP stays under the 2 GiB limit for a
release file. Setup, for a source installation, downloads Whisper Turbo, Parakeet
and the GPU models your computer can run: Cohere Transcribe 2 Nano with a GPU that
has a Vulkan driver, and the Intel-GPU Whisper model (about 0.83 GB) with an Intel
GPU. Every other model downloads from **Settings → Models**.

The most accurate model, the full Cohere Transcribe 2 (about 2.35 GB), is too large
for the release file, so a new copy fetches it by itself. On its first start, when
this PC has a graphics processor whose driver reports enough memory for the model
(its size plus 20 %) and the disk has room, Whistle downloads it from Hugging Face
in the background, without asking. You dictate with the bundled model meanwhile.
The first-run guide, the line under the status, the tray menu and **Settings →
Models** show how far it is, and each has a button that stops it. When the file
has passed its checksum and no dictation is running, Whistle starts using it; if
it cannot start on this PC, the model before comes back. This is the only time
Whistle goes online without a click; *Privacy and local storage* says when it
does not happen.

On first start the app uses the first of these that is installed and can run:
Cohere Transcribe 2, Nano, the Intel-GPU Whisper model, Whisper Turbo on the CPU,
then Parakeet. A fresh portable copy therefore starts on Nano when the PC has a
GPU with a Vulkan driver that fits it, otherwise on Parakeet. If the GPU model it
picks cannot start, it loads the next installed model further down that order,
tells you and keeps that one. When the GPU could run a better model that is not
downloaded and is not being fetched already, the first-run guide offers it with a
download button; the model is then fetched in the background and used when it is
there. A model
downloaded later is chosen with **Use this model** in **Settings → Models**, or in
the **Speech model** list in **Settings → General**, and is used after **Save**.
Live text while you speak, meeting captions and model fine-tuning remain future work.

## Install

### Windows Setup program

1. Download the latest `Whistle-v*-windows-x64-setup.exe` from the **Releases**
   page of this repository.
2. Run it. It installs for your user account only and needs no administrator
   rights. If Windows shows "Windows protected your PC", choose **More info**,
   then **Run anyway**: the Setup program is unsigned.
3. Leave **Start Whistle now** ticked and wait for **Ready**. Whistle stays in the
   tray next to the clock; Windows may keep its icon behind the **^** arrow.

Setup adds a Start menu entry and, with its two boxes left ticked, a desktop icon
and a start with Windows. It installs the same files as the portable release
below. A later version installs over it and keeps your settings and downloaded
models; it asks about neither box again, so a desktop icon you deleted stays
away. Remove Whistle under **Installed apps** in Windows; the uninstaller asks
before it deletes your settings and models. Quit Whistle from its tray menu
before you run Setup or the uninstaller.

### Portable Windows release

1. Download the latest `Whistle-v*-windows-x64.zip` from the **Releases** page of
   this repository.
2. Extract the entire archive to a folder you can write to. Keep the executable,
   `_internal/`, `models/`, and supporting files together.
3. Open **Whistle.exe** and wait for **Ready**.

Until version 0.6.0 the app was called Whistle Dictation. If that version is still
running, quit it from its tray menu before you start Whistle; see
[Coming from Whistle Dictation](docs/USER_GUIDE.md#coming-from-whistle-dictation).

No separate Python installation or GPU is required. Neither the Setup program nor
the portable build is signed. The release includes `SHA256SUMS.txt` for the ZIP and
a `.sha256` file for the Setup program; use `Get-FileHash -Algorithm SHA256` to
compare your download with its recorded hash. See the
[portable instructions](docs/PORTABLE.md) for the folder layout.

### Run from source

Use a Windows desktop session, a microphone, and **64-bit Python 3.12**. The initial
build and runtime were validated on Windows 11 AMD64. ARM64 runtime artifacts exist,
but ARM64 execution has not been validated by this project.

Clone the repository into a writable directory, open PowerShell there, and run:

```powershell
git clone <address of this repository> whistle
Set-Location whistle
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1 -SkipDev
.\Run.cmd
```

Setup creates `.venv/`, installs locked dependencies, and downloads the pinned
Cactus Whistle runtime, Whisper Turbo and Parakeet models, plus the GPU models your
computer can run (see above). It verifies their hashes and loads the selected
engine. Allow several gigabytes for model/app files and temporary download space.
Dictation uses local files after setup. Omit `-SkipDev` to install development
tools too.

## First dictation

1. The home page shows a short guide the first time. Tick the languages you
   dictate in, then click in the practice box, hold **Right Ctrl**, say a sentence
   and let go. Your words appear in the box.
2. Click **Run a quick check…** in the guide, or **Quick check** at the top of the
   window, once: it confirms that Windows delivers your key, that the microphone hears
   you, and that typing and pasting work on this PC.
3. Open any application, click into a text field, hold **Right Ctrl** and speak.
4. For longer text, double-tap **Right Ctrl** and talk; each sentence is written
   when you pause. Press the key once to finish.

To use another key, open **Settings → General**, click **Press a key…** and press
it. **Compare models** shows which downloaded model understands you best.
If text does not appear somewhere, click the field and press **Alt+Shift+Z** to
write the last dictation again, or switch to pasting in **Settings → Output**.
Closing the window keeps the app running in the tray; use the tray menu's **Quit**
to exit.

Read the [user guide](docs/USER_GUIDE.md) for daily use, settings, cancellation, and
recovering a transcript. Use [troubleshooting](docs/TROUBLESHOOTING.md) for setup,
microphone, shortcut, and insertion problems.

## Privacy and local storage

Recognition always runs on your computer with local model files; the runtime is
configured for offline operation and publisher telemetry is disabled. Recordings of
recent dictations are kept in memory only, never written to disk. History text is
saved to `data/history.json` only if you turn that on.

Model files come from Hugging Face. A download starts when you click **Download**,
when you run setup, and once by itself: on the first start of a new copy, for
Cohere Transcribe 2, as described under *What it does*. Hugging Face then sees what any
download shows: your IP address, the file that is asked for, and the versions of the
download library and of Python. No account, audio, text or usage data is sent. The download that
starts by itself does not happen on a PC that is not sure to run the model, in a
copy that already has settings (an update keeps the model you use), after you
stopped it, after you chose a model yourself, or after it failed on three starts.
Whistle cannot tell a metered connection from another one: stop the download if
2.35 GB matters on yours. A download that was interrupted goes on from where it
was.

Everything that could send data or act on other applications is off by default.
With AI clean-up on, transcript text (never audio) goes to the server you choose;
the default is Ollama on this computer. API keys are read from an environment
variable you name and never stored.

`data/settings.json` stores your settings, dictionary, and replacements.
`data/stats.json` stores five numbers for the home page (word counts, speaking
time, the date of the "today" count) and never any text.
`data/app.log` contains bounded, rotating operational logs such as durations,
character counts, and error categories, without speech text, audio, dictionary
entries, or window titles. Source installs keep `data/` in the project; portable
installs keep it beside the executable. These local files are excluded from Git.

By default insertion types the text and leaves the clipboard alone; the optional
paste method restores your clipboard afterwards. **Copy transcript** intentionally
replaces its contents. The app adds itself to Windows startup only if you turn on
**Start with Windows**, and to the Start menu only if you turn on **Show Whistle in
the Start menu**.

## Current limits and validation

The app inserts text only after transcription of the complete recording. Longer
audio is divided into clips of at most 28 seconds, then combined for delivery.
Recording ends at the configured limit (five minutes by default) or a 96 MB raw
sample budget. That budget is not the application's total memory usage.

A single dictation key is read through a low-level keyboard hook, as other
dictation and hotkey tools do. The hook looks only for that one key, ignores
simulated keystrokes, and stores or sends nothing; security software may still ask
about it.

Insertion checks the foreground window, focused native control, and process.
Browser and Electron fields can share native handles, so switching visual fields
within a window is not reliably detected. Some applications, especially elevated
ones, reject simulated Unicode input. A successful Windows input call also does
not prove that the receiving field accepted all characters. Review the destination
before copying after partial delivery.

The initial build passed **156 automated tests and 19 subtests**, native model
diagnostics, synthetic speech recognition, and source/portable startup checks.
Version 0.8.2 passes **763 automated tests and 19 subtests** from source. A
packaged copy of version 0.8.1 passed the doctor and the offscreen start test in
each of the four designs, downloaded Cohere Transcribe 2 with its own downloader
and loaded it. The release ZIP of version 0.6.0 was unpacked into an
empty folder and checked there: the doctor, the offscreen start test, a model
download and the transcription of a recorded clip all passed. Measurements and what has not been checked by hand are listed in the
[changelog](CHANGELOG.md): physical key presses, a live microphone, and typing and
pasting into real applications still need the in-app **Quick check** on your
desktop.
Live microphone quality and actual insertion into your intended applications
remain desktop acceptance work. Those results are recorded in the
[validation record](docs/VALIDATION.md), with a reproducible manual checklist in
[acceptance](docs/ACCEPTANCE.md). No personal-voice accuracy or latency guarantee
is established by the synthetic speech results.

## Documentation and development

| Document | Purpose |
| --- | --- |
| [User guide](docs/USER_GUIDE.md) | Daily workflow, settings reference, privacy, and transcript recovery |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Diagnose setup, device, shortcut, and text-delivery failures |
| [Development guide](docs/DEVELOPMENT.md) | Source setup, tests, diagnostics, and portable builds |
| [Architecture and delivery plan](docs/ARCHITECTURE.md) | Components, lifecycle, design decisions, and future validation |
| [Acceptance checklist](docs/ACCEPTANCE.md) | Application compatibility, live speech, and performance evaluation |
| [Validation record](docs/VALIDATION.md) | Measured results and outstanding manual checks |
| [Benchmarks](docs/BENCHMARKS.md) | Speed and word error rate of every engine on the same English and German recordings |
| [Runtime findings](docs/runtime-findings.md) | Pinned Cactus Whistle API, artifacts, hashes, and integration constraints |
| [Accuracy upgrade investigation](docs/ACCURACY_UPGRADE.md) | Accent-focused English evaluation and recognition adaptation plan |
| [Third-party components](THIRD_PARTY.md) | Dependency attribution and bundled license resources |

For development, run `Setup.ps1` without `-SkipDev`, then follow the
[development guide](docs/DEVELOPMENT.md). The app takes its name from Cactus Whistle,
the first speech model it ran; it is an independent Windows application. The Python
package, the command and this repository are called `whistle` as well.

## License

Application source is released under the [MIT License](LICENSE). Third-party
libraries and model weights retain their own licenses; see
[THIRD_PARTY.md](THIRD_PARTY.md) and the release's bundled `licenses/` resources.
