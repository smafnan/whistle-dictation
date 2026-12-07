# Whistle Dictation

Local speech-to-text for Windows. Click a textbox, hold **Ctrl+Alt+Shift+Space**
while you speak and let go, or tap it once to start and again to stop. Speech is
recognized on your computer by Whisper large-v3-turbo by default; Parakeet (several
times faster on a CPU), Whisper small (which can translate) and the compact Whistle
model are available in Settings.

**Version 0.4.0 · Experimental · Windows AMD64**

[Download Windows release](https://github.com/smafnan/whistle-dictation/releases/latest)
· [User guide](docs/USER_GUIDE.md)
· [Report an issue](https://github.com/smafnan/whistle-dictation/issues)

![Whistle Dictation desktop interface](docs/app-preview.png)

## What it does

- Global hotkey: hold to talk, tap to keep recording, or press-to-toggle; Escape cancels.
- Five offline models with in-app, checksum-verified downloads, and **Check my voice**,
  which compares every downloaded model on sentences you read and lets you pick the best.
- Recording overlay with a live level meter and "too quiet" / "too loud" warnings.
- Personal dictionary with near-miss correction, filler-word removal, exact
  replacements, and optional AI clean-up through a local (Ollama) or online model.
- History of recent dictations; re-transcribe any of them with another model.
- Text typed into the focused field after checking it did not change; optional
  paste (clipboard restored, kept out of Win+V history) and Enter / Ctrl+Enter.
- Optional start with Windows, always-open microphone with 0.3 s pre-roll, speaker
  muting while recording, idle model unloading, sound themes, and command-line control.

All recognizers run speech locally. Setup downloads Whisper Turbo (about 1.62 GB)
and Parakeet (about 0.67 GB); other models download from **Settings → Models**.
Live text while you speak, meeting captions and model fine-tuning remain future work.

## Install

### Portable Windows release

1. Download the latest `WhistleDictation-v*-windows-x64.zip` from
   [GitHub Releases](https://github.com/smafnan/whistle-dictation/releases/latest).
2. Extract the entire archive to a folder you can write to. Keep the executable,
   `_internal/`, `models/`, and supporting files together.
3. Open **WhistleDictation.exe** and wait for **Ready**.

No separate Python installation or GPU is required. The portable build is unsigned.
The release includes `SHA256SUMS.txt`; use `Get-FileHash -Algorithm SHA256` to
compare your downloaded archive with its recorded hash. See the
[portable instructions](docs/PORTABLE.md) for the folder layout.

### Run from source

Use a Windows desktop session, a microphone, and **64-bit Python 3.12**. The initial
build and runtime were validated on Windows 11 AMD64. ARM64 runtime artifacts exist,
but ARM64 execution has not been validated by this project.

Clone the repository into a writable directory, open PowerShell there, and run:

```powershell
git clone https://github.com/smafnan/whistle-dictation.git
Set-Location whistle-dictation
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1 -SkipDev
.\Run.cmd
```

Setup creates `.venv/`, installs locked dependencies, and downloads the pinned
Whistle runtime, Whisper Turbo and Parakeet models. It verifies their hashes and
loads the selected engine. Allow several gigabytes for model/app files and temporary
download space. Dictation uses local files after setup. Omit `-SkipDev` to install
development tools too.

## First dictation

1. In the app, click **Test microphone**, speak a short sentence, and click
   **Stop recording**. Review the transcript; this test never types into another app.
2. Open Notepad and click inside its text area.
3. Hold **Ctrl+Alt+Shift+Space**, speak, then let go. A quick tap instead keeps
   recording until you tap the shortcut again.
4. Keep the same field focused until processing completes and your text appears.

Click **Check my voice…** to see which downloaded model understands you best, and
open **Settings** for the shortcut behaviour, microphone, language, vocabulary,
insertion, AI clean-up, and the other options.
If Windows reports that the shortcut is unavailable, choose another. Closing the
window keeps the app running in the tray; use the tray menu's **Quit** to exit.

Read the [user guide](docs/USER_GUIDE.md) for daily use, settings, cancellation, and
recovering a transcript. Use [troubleshooting](docs/TROUBLESHOOTING.md) for setup,
microphone, shortcut, and insertion problems.

## Privacy and local storage

Recognition always runs on your computer with local model files; the runtime is
configured for offline operation and publisher telemetry is disabled. Recordings of
recent dictations are kept in memory only, never written to disk. History text is
saved to `data/history.json` only if you turn that on.

Everything that could send data or act on other applications is off by default.
With AI clean-up on, transcript text (never audio) goes to the server you choose;
the default is Ollama on this computer. API keys are read from an environment
variable you name and never stored.

`data/settings.json` stores your settings, dictionary, and replacements.
`data/app.log` contains bounded, rotating operational logs such as durations,
character counts, and error categories, without speech text, audio, dictionary
entries, or window titles. Source installs keep `data/` in the project; portable
installs keep it beside the executable. These local files are excluded from Git.

By default insertion types the text and leaves the clipboard alone; the optional
paste method restores your clipboard afterwards. **Copy transcript** intentionally
replaces its contents. The app adds itself to Windows startup only if you turn on
**Start with Windows**.

## Current limits and validation

The app inserts text only after transcription of the complete recording. Longer
audio is divided into clips of at most 28 seconds, then combined for delivery.
Recording ends at the configured limit (five minutes by default) or a 96 MB raw
sample budget. That budget is not the application's total memory usage.

Insertion checks the foreground window, focused native control, and process.
Browser and Electron fields can share native handles, so switching visual fields
within a window is not reliably detected. Some applications, especially elevated
ones, reject simulated Unicode input. A successful Windows input call also does
not prove that the receiving field accepted all characters. Review the destination
before copying after partial delivery.

The initial build passed **156 automated tests and 19 subtests**, native model
diagnostics, synthetic speech recognition, and source/portable startup checks.
Version 0.4.0 passes **371 automated tests and 19 subtests** from source; its
portable build has not been produced yet. Native checks are listed in the
[changelog](CHANGELOG.md); live microphone use, pasting and Enter in real
applications still need desktop checks.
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
| [Runtime findings](docs/runtime-findings.md) | Pinned Whistle API, artifacts, hashes, and integration constraints |
| [Accuracy upgrade investigation](docs/ACCURACY_UPGRADE.md) | Accent-focused English evaluation and recognition adaptation plan |
| [Third-party components](THIRD_PARTY.md) | Dependency attribution and bundled license resources |

For development, run `Setup.ps1` without `-SkipDev`, then follow the
[development guide](docs/DEVELOPMENT.md). This project integrates Cactus Whistle;
it is an independent Windows application.

## License

Application source is released under the [MIT License](LICENSE). Third-party
libraries and model weights retain their own licenses; see
[THIRD_PARTY.md](THIRD_PARTY.md) and the release's bundled `licenses/` resources.
